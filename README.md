# Envoy Gateway Example

This repository contains a complete example deployment of [Envoy Gateway](https://gateway.envoyproxy.io/) using Helm charts. It demonstrates how to set up an API gateway with routing capabilities in Kubernetes.

## Overview

This example includes:
- **Envoy Gateway** deployment via Helm chart dependency
- **GatewayClass** resource for Envoy Gateway controller
- **Gateway** resource with HTTP listener
- **HTTPRoute** resources for traffic routing
- **Example backend application** (echo server) for testing
- **Migration script** to convert ingress-nginx Ingress to Gateway API

## 🔄 Migrating from ingress-nginx?

If you're currently using ingress-nginx and want to migrate to Envoy Gateway:

1. Check out the [MIGRATION-GUIDE.md](MIGRATION-GUIDE.md) for detailed instructions
2. Use the [migrate-ingress.py](migrate-ingress.py) script to automatically convert your Ingress resources:

```bash
# Preview migration
./migrate-ingress.py --dry-run

# Export to files for review
./migrate-ingress.py --output-dir ./migrated

# Or apply directly
./migrate-ingress.py --apply
```

See [examples/ingress-samples/](examples/ingress-samples/) for example Ingress resources to test with.

## Prerequisites

- Kubernetes cluster (v1.25+)
- kubectl configured to access your cluster
- Helm 3.x installed
- Gateway API CRDs (automatically installed with Envoy Gateway)

## Quick Start

Minikube setup
```bash
minikube start

```

### 1. Install the Helm Chart

From the root of this repository, run:

```bash
# Update Helm dependencies to pull Envoy Gateway chart
cd helm/envoy-gateway-example
helm dependency update

# Install the chart
helm upgrade -i envoy-gateway-example . \
  --namespace envoy-gateway-system \
  --create-namespace
```

### 2. Verify the Installation

Check that Envoy Gateway is running:

```bash
kubectl wait --timeout=5m -n envoy-gateway-system \
  deployment/envoy-default-eg-gateway-25fa453d \
  --for=condition=Available
```

Check the Gateway status:

```bash
kubectl get gateway -n default
kubectl get httproute -n default
```

### 3. Test the Deployment

#### For Minikube (Recommended: Port Forward)

The simplest way to test on minikube, especially with Docker driver on macOS:

```bash
# Get the gateway service name
export GATEWAY_SVC=$(kubectl get svc -n envoy-gateway-system \
  -l gateway.envoyproxy.io/owning-gateway-name=eg-gateway \
  -o jsonpath='{.items[0].metadata.name}')

# Port forward to local port 8080
kubectl port-forward -n envoy-gateway-system svc/$GATEWAY_SVC 8080:80
```

In another terminal, test the backend service:

```bash
curl -H "Host: www.example.com" http://localhost:8080/
```

#### For Minikube with LoadBalancer (Alternative)

If you prefer to use LoadBalancer type in minikube, run this in a separate terminal:

```bash
minikube tunnel
```

## Configuration

### values.yaml Structure

The chart is configured through [helm/envoy-gateway-example/values.yaml](helm/envoy-gateway-example/values.yaml). Key sections include:

#### Envoy Gateway Installation

```yaml
envoyGateway:
  install: true  # Install Envoy Gateway as a dependency
```

#### Gateway Configuration

```yaml
gateway:
  name: eg-gateway
  namespace: default
  listeners:
    - name: http
      protocol: HTTP
      port: 80
```

#### Backend Application

```yaml
exampleApp:
  enabled: true
  name: backend
  replicas: 2
```

#### HTTP Routing

```yaml
httpRoute:
  name: backend-route
  hostnames:
    - "www.example.com"
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /
```

### Customization Examples

#### Disable the Example Backend

```bash
helm install envoy-gateway-example . \
  --set exampleApp.enabled=false
```

#### Add Multiple Routes

Edit [values.yaml](helm/envoy-gateway-example/values.yaml) and add to `additionalRoutes`:

```yaml
additionalRoutes:
  - name: api-route
    namespace: default
    hostnames:
      - "api.example.com"
    rules:
      - matches:
          - path:
              type: PathPrefix
              value: /api
        backendRefs:
          - name: api-backend
            port: 8080
```

#### Configure HTTPS

Uncomment the HTTPS listener in [values.yaml](helm/envoy-gateway-example/values.yaml):

```yaml
listeners:
  - name: http
    protocol: HTTP
    port: 80
  - name: https
    protocol: HTTPS
    port: 443
    tls:
      mode: Terminate
      certificateRefs:
        - kind: Secret
          name: example-tls-cert
```

Then create a TLS secret:

```bash
kubectl create secret tls example-tls-cert \
  --cert=path/to/cert.pem \
  --key=path/to/key.pem \
  -n default
```

## Architecture

```
┌─────────────┐
│   Client    │
└──────┬──────┘
       │
       │ HTTP Request
       ▼
┌─────────────────────┐
│  Envoy Gateway      │
│  (Gateway Resource) │
└──────┬──────────────┘
       │
       │ Routes via HTTPRoute
       ▼
┌─────────────────────┐
│  Backend Service    │
│  (echo-basic)       │
└─────────────────────┘
```

## Gateway API Resources

This example uses three core Gateway API resources that work together:

### 1. GatewayClass

**What it is**: Cluster-wide resource that defines which controller manages Gateways.

**Your setup**: Uses `eg` GatewayClass with Envoy Gateway controller (`gateway.envoyproxy.io/gatewayclass-controller`)

**Check status**:
```bash
kubectl get gatewayclass eg
```

### 2. Gateway

**What it is**: Represents the load balancer/proxy that receives traffic. Like a physical load balancer with specific ports and protocols.

**Your setup**:
- Name: `eg-gateway` in `default` namespace
- Listener: HTTP on port 80
- Automatically creates Envoy proxy deployment and LoadBalancer service

**What Envoy Gateway creates for you**:
- Deployment: `envoy-default-eg-gateway-*` (the actual Envoy proxy pods)
- Service: `envoy-default-eg-gateway-*` (LoadBalancer to access the Gateway)

**Check status**:
```bash
kubectl get gateway eg-gateway -n default
kubectl get svc,deploy -n envoy-gateway-system -l gateway.envoyproxy.io/owning-gateway-name=eg-gateway
```

### 3. HTTPRoute

**What it is**: Defines routing rules - how HTTP requests are matched and routed to backend services.

**Your setup**:
- Hostname: `www.example.com`
- Path: All paths starting with `/` (PathPrefix)
- Backend: `backend` service on port 3000

**Check status**:
```bash
kubectl get httproute backend-route -n default
```

### How They Connect

```
GatewayClass (eg)
    ↓ manages
Gateway (eg-gateway)
    ↓ port 80 listener
HTTPRoute (backend-route)
    ↓ hostname: www.example.com, path: /
Service (backend)
    ↓ port 3000
Pods (backend-xxx)
```

**📖 For detailed information**, see [GATEWAY-API-GUIDE.md](GATEWAY-API-GUIDE.md) which covers:
- Detailed field explanations
- Advanced routing patterns (traffic splitting, header matching, etc.)
- HTTPS/TLS configuration
- Request manipulation
- Troubleshooting and debugging
- Best practices


## References

- [Envoy Gateway Documentation](https://gateway.envoyproxy.io/)
- [Gateway API Specification](https://gateway-api.sigs.k8s.io/)
- [Envoy Gateway GitHub](https://github.com/envoyproxy/gateway)
- [Helm Chart Documentation](https://gateway.envoyproxy.io/docs/install/gateway-helm-api/)


