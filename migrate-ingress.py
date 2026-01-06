#!/usr/bin/env python3
"""
Ingress to Gateway API Migration Script

This script converts ingress-nginx Ingress resources to Gateway API HTTPRoute resources
compatible with Envoy Gateway.

Usage:
  # Dry run (preview changes)
  ./migrate-ingress.py --dry-run

  # Dry run for specific ingress
  ./migrate-ingress.py --dry-run --ingress my-ingress -n my-namespace

  # Apply migration
  ./migrate-ingress.py --apply

  # Export to files
  ./migrate-ingress.py --output-dir ./migrated-resources
"""

import argparse
import json
import subprocess
import sys
import yaml
from typing import Dict, List, Any, Optional
from pathlib import Path


class IngressMigrator:
    def __init__(self, gateway_name: str = "eg-gateway", gateway_namespace: str = "default"):
        self.gateway_name = gateway_name
        self.gateway_namespace = gateway_namespace
        self.warnings = []
        self.unsupported_annotations = []

    def run_kubectl(self, args: List[str]) -> str:
        """Run kubectl command and return output."""
        try:
            result = subprocess.run(
                ["kubectl"] + args,
                capture_output=True,
                text=True,
                check=True
            )
            return result.stdout
        except subprocess.CalledProcessError as e:
            print(f"Error running kubectl: {e.stderr}", file=sys.stderr)
            sys.exit(1)

    def get_ingresses(self, namespace: Optional[str] = None, name: Optional[str] = None) -> List[Dict]:
        """Get Ingress resources from cluster."""
        args = ["get", "ingress"]

        if namespace:
            args.extend(["-n", namespace])
        else:
            args.append("--all-namespaces")

        if name:
            args.append(name)

        args.extend(["-o", "json"])

        output = self.run_kubectl(args)
        data = json.loads(output)

        if "items" in data:
            return data["items"]
        else:
            return [data]

    def convert_path_type(self, path_type: str) -> str:
        """Convert Ingress pathType to Gateway API path type."""
        mapping = {
            "Exact": "Exact",
            "Prefix": "PathPrefix",
            "ImplementationSpecific": "PathPrefix"  # Default to PathPrefix
        }
        return mapping.get(path_type, "PathPrefix")

    def process_annotations(self, annotations: Dict[str, str]) -> Dict[str, Any]:
        """
        Process ingress-nginx annotations and convert to Gateway API filters/config.

        Returns a dict with:
        - filters: List of HTTPRoute filters
        - warnings: List of unsupported annotations
        """
        if not annotations:
            return {"filters": [], "warnings": []}

        filters = []
        warnings = []

        # Rewrite annotations
        if "nginx.ingress.kubernetes.io/rewrite-target" in annotations:
            rewrite_target = annotations["nginx.ingress.kubernetes.io/rewrite-target"]
            filters.append({
                "type": "URLRewrite",
                "urlRewrite": {
                    "path": {
                        "type": "ReplaceFullPath",
                        "replaceFullPath": rewrite_target
                    }
                }
            })

        # Header modifications
        if "nginx.ingress.kubernetes.io/configuration-snippet" in annotations:
            warnings.append("configuration-snippet: Custom nginx config not directly translatable")

        # CORS
        if "nginx.ingress.kubernetes.io/enable-cors" in annotations:
            warnings.append("enable-cors: CORS needs to be configured via Envoy Gateway SecurityPolicy")

        # Rate limiting
        if "nginx.ingress.kubernetes.io/limit-rps" in annotations:
            warnings.append("limit-rps: Rate limiting needs to be configured via Envoy Gateway BackendTrafficPolicy")

        # Auth annotations
        auth_annotations = [
            "nginx.ingress.kubernetes.io/auth-url",
            "nginx.ingress.kubernetes.io/auth-signin",
            "nginx.ingress.kubernetes.io/auth-type"
        ]
        for ann in auth_annotations:
            if ann in annotations:
                warnings.append(f"{ann}: Authentication needs to be configured via Envoy Gateway SecurityPolicy")

        # SSL/TLS redirect
        if annotations.get("nginx.ingress.kubernetes.io/ssl-redirect") == "true":
            warnings.append("ssl-redirect: Configure HTTPS listener and redirect via Gateway API")

        # Backend protocol
        if "nginx.ingress.kubernetes.io/backend-protocol" in annotations:
            protocol = annotations["nginx.ingress.kubernetes.io/backend-protocol"]
            if protocol.upper() != "HTTP":
                warnings.append(f"backend-protocol: {protocol} - Ensure backend service supports this protocol")

        # Canary annotations
        canary_annotations = [
            "nginx.ingress.kubernetes.io/canary",
            "nginx.ingress.kubernetes.io/canary-weight",
            "nginx.ingress.kubernetes.io/canary-by-header"
        ]
        if any(ann in annotations for ann in canary_annotations):
            warnings.append("canary-*: Canary deployments can be done via HTTPRoute backendRefs with weights")

        return {"filters": filters, "warnings": warnings}

    def convert_tls_to_listeners(self, tls_config: List[Dict]) -> List[Dict]:
        """Convert Ingress TLS config to Gateway listener suggestions."""
        listeners = []

        for tls in tls_config:
            hosts = tls.get("hosts", [])
            secret_name = tls.get("secretName")

            listener = {
                "name": "https",
                "protocol": "HTTPS",
                "port": 443,
                "tls": {
                    "mode": "Terminate",
                    "certificateRefs": [
                        {
                            "kind": "Secret",
                            "name": secret_name
                        }
                    ]
                }
            }

            if len(hosts) == 1:
                listener["hostname"] = hosts[0]

            listeners.append(listener)

        return listeners

    def convert_ingress_to_httproute(self, ingress: Dict) -> Dict:
        """Convert an Ingress resource to HTTPRoute."""
        metadata = ingress["metadata"]
        spec = ingress["spec"]

        # Base HTTPRoute
        httproute = {
            "apiVersion": "gateway.networking.k8s.io/v1",
            "kind": "HTTPRoute",
            "metadata": {
                "name": metadata["name"],
                "namespace": metadata.get("namespace", "default"),
                "labels": metadata.get("labels", {}),
                "annotations": {
                    "migrated-from": "ingress-nginx",
                    "original-ingress": metadata["name"]
                }
            },
            "spec": {
                "parentRefs": [
                    {
                        "name": self.gateway_name,
                        "namespace": self.gateway_namespace
                    }
                ],
                "rules": []
            }
        }

        # Add original annotations as comments
        if metadata.get("annotations"):
            httproute["metadata"]["annotations"]["original-ingress-annotations"] = json.dumps(
                metadata["annotations"]
            )

        # Process annotations for filters
        annotation_result = self.process_annotations(metadata.get("annotations", {}))
        global_filters = annotation_result["filters"]
        self.warnings.extend(annotation_result["warnings"])

        # Process TLS
        if spec.get("tls"):
            tls_listeners = self.convert_tls_to_listeners(spec["tls"])
            self.warnings.append(
                f"TLS configured: Add HTTPS listener to Gateway. Example listeners provided in migration notes."
            )

        # Collect all hostnames
        hostnames = set()

        # Process rules
        rules_by_host = {}

        # Handle default backend
        default_backend = spec.get("defaultBackend")

        # Process each rule
        for rule in spec.get("rules", []):
            host = rule.get("host")
            if host:
                hostnames.add(host)

            http_paths = rule.get("http", {}).get("paths", [])

            for path_spec in http_paths:
                path = path_spec.get("path", "/")
                path_type = self.convert_path_type(path_spec.get("pathType", "Prefix"))
                backend = path_spec.get("backend", {})

                # Create match
                match = {
                    "path": {
                        "type": path_type,
                        "value": path
                    }
                }

                # Create backend ref
                backend_ref = None
                if "service" in backend:
                    service = backend["service"]
                    backend_ref = {
                        "name": service["name"],
                        "port": service.get("port", {}).get("number") or service.get("port", {}).get("name")
                    }

                # Group by host
                host_key = host or "*"
                if host_key not in rules_by_host:
                    rules_by_host[host_key] = []

                rule_entry = {
                    "matches": [match],
                    "backendRefs": [backend_ref] if backend_ref else []
                }

                # Add filters if any
                if global_filters:
                    rule_entry["filters"] = global_filters

                rules_by_host[host_key].append(rule_entry)

        # Handle default backend if no rules
        if default_backend and not rules_by_host:
            backend_ref = None
            if "service" in default_backend:
                service = default_backend["service"]
                backend_ref = {
                    "name": service["name"],
                    "port": service.get("port", {}).get("number") or service.get("port", {}).get("name")
                }

            rules_by_host["*"] = [{
                "matches": [{"path": {"type": "PathPrefix", "value": "/"}}],
                "backendRefs": [backend_ref] if backend_ref else []
            }]

        # Combine rules (simplified - in reality might want one HTTPRoute per host)
        all_rules = []
        for host_rules in rules_by_host.values():
            all_rules.extend(host_rules)

        httproute["spec"]["rules"] = all_rules

        # Add hostnames if any
        if hostnames:
            httproute["spec"]["hostnames"] = sorted(list(hostnames))

        return httproute

    def migrate(self, namespace: Optional[str] = None, name: Optional[str] = None,
                dry_run: bool = True, output_dir: Optional[str] = None) -> List[Dict]:
        """
        Migrate Ingress resources to HTTPRoutes.

        Args:
            namespace: Specific namespace to migrate from
            name: Specific ingress name to migrate
            dry_run: If True, don't apply changes
            output_dir: If provided, write resources to files instead of applying

        Returns:
            List of HTTPRoute resources
        """
        self.warnings = []

        # Get ingresses
        ingresses = self.get_ingresses(namespace, name)

        if not ingresses:
            print("No Ingress resources found.")
            return []

        print(f"Found {len(ingresses)} Ingress resource(s) to migrate\n")

        httproutes = []

        for ingress in ingresses:
            ing_name = ingress["metadata"]["name"]
            ing_ns = ingress["metadata"].get("namespace", "default")

            print(f"Migrating Ingress: {ing_ns}/{ing_name}")

            httproute = self.convert_ingress_to_httproute(ingress)
            httproutes.append(httproute)

            if output_dir:
                # Write to file
                output_path = Path(output_dir)
                output_path.mkdir(parents=True, exist_ok=True)

                filename = f"httproute-{ing_ns}-{ing_name}.yaml"
                filepath = output_path / filename

                with open(filepath, 'w') as f:
                    yaml.dump(httproute, f, default_flow_style=False, sort_keys=False)

                print(f"  → Written to: {filepath}")

            elif not dry_run:
                # Apply to cluster
                try:
                    yaml_content = yaml.dump(httproute, default_flow_style=False)
                    result = subprocess.run(
                        ["kubectl", "apply", "-f", "-"],
                        input=yaml_content,
                        capture_output=True,
                        text=True,
                        check=True
                    )
                    print(f"  → Applied: {result.stdout.strip()}")
                except subprocess.CalledProcessError as e:
                    print(f"  → Error applying: {e.stderr}", file=sys.stderr)
            else:
                # Dry run - just show YAML
                print(f"  → HTTPRoute preview:")
                yaml_content = yaml.dump(httproute, default_flow_style=False, sort_keys=False)
                for line in yaml_content.split('\n'):
                    print(f"    {line}")

            print()

        # Print warnings
        if self.warnings:
            print("\n⚠️  Migration Warnings:")
            print("=" * 60)
            for warning in set(self.warnings):  # Deduplicate
                print(f"  - {warning}")
            print()
            print("See MIGRATION-GUIDE.md for details on handling these items.")

        return httproutes


def main():
    parser = argparse.ArgumentParser(
        description="Migrate ingress-nginx Ingress resources to Gateway API HTTPRoutes"
    )
    parser.add_argument(
        "--ingress",
        help="Specific Ingress name to migrate"
    )
    parser.add_argument(
        "-n", "--namespace",
        help="Namespace to migrate from (default: all namespaces)"
    )
    parser.add_argument(
        "--gateway-name",
        default="eg-gateway",
        help="Name of the Gateway to attach routes to (default: eg-gateway)"
    )
    parser.add_argument(
        "--gateway-namespace",
        default="default",
        help="Namespace of the Gateway (default: default)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without applying"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes to cluster"
    )
    parser.add_argument(
        "--output-dir",
        help="Output directory for generated HTTPRoute YAML files"
    )

    args = parser.parse_args()

    # Validate arguments
    if args.apply and args.output_dir:
        print("Error: Cannot use --apply and --output-dir together", file=sys.stderr)
        sys.exit(1)

    if not args.dry_run and not args.apply and not args.output_dir:
        print("Error: Must specify --dry-run, --apply, or --output-dir", file=sys.stderr)
        sys.exit(1)

    # Create migrator
    migrator = IngressMigrator(
        gateway_name=args.gateway_name,
        gateway_namespace=args.gateway_namespace
    )

    # Run migration
    httproutes = migrator.migrate(
        namespace=args.namespace,
        name=args.ingress,
        dry_run=not args.apply,
        output_dir=args.output_dir
    )

    print(f"\n✅ Migration complete! Generated {len(httproutes)} HTTPRoute(s)")

    if args.dry_run:
        print("\nTo apply these changes, run with --apply")
    elif args.output_dir:
        print(f"\nTo apply these changes, run: kubectl apply -f {args.output_dir}/")


if __name__ == "__main__":
    main()
