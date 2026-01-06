# Gateway API Resources Guide

This guide explains the Gateway API resources used in this Envoy Gateway deployment and how they work together.

## Overview

The Gateway API is a Kubernetes standard (SIG-Network) that provides a modern, extensible API for configuring ingress traffic. It's the successor to the Ingress API and provides much more flexibility and control.

## Resource Hierarchy

```
GatewayClass (cluster-scoped)
    ↓
Gateway (namespaced)
    ↓
HTTPRoute/GRPCRoute (namespaced)
    ↓
Service (namespaced)
```

---

## 1. GatewayClass

**Purpose**: Defines the controller that manages Gateway resources.

**Scope**: Cluster-wide (not namespaced)

**Analogy**: Like an IngressClass - it tells Kubernetes which controller should handle your Gateways.

### Your Configuration

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: eg
spec:
  controllerName: gateway.envoyproxy.io/gatewayclass-controller
```

### Key Fields

| Field | Purpose | Your Value |
|-------|---------|------------|
| `metadata.name` | Name of the GatewayClass | `eg` |
| `spec.controllerName` | Which controller manages this class | `gateway.envoyproxy.io/gatewayclass-controller` |

### Status

Check your GatewayClass status:
```bash
kubectl get gatewayclass eg -o jsonpath='{.status.conditions}' | jq
```

**Conditions**:
- ✅ **Accepted: True** - Envoy Gateway recognized and accepted this GatewayClass

### Configuration in values.yaml

```yaml
gatewayClass:
  name: eg
  controllerName: gateway.envoyproxy.io/gatewayclass-controller
```

---

## 2. Gateway

**Purpose**: Represents a load balancer that accepts traffic and routes it based on attached Routes.

**Scope**: Namespaced

**Analogy**: Like a physical load balancer or reverse proxy - it defines the entry point into your cluster with specific listeners (ports/protocols).

### Your Configuration

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: eg-gateway
  namespace: default
spec:
  gatewayClassName: eg
  listeners:
  - name: http
    protocol: HTTP
    port: 80
```

### Key Fields

| Field | Purpose | Your Value |
|-------|---------|------------|
| `spec.gatewayClassName` | Which GatewayClass to use | `eg` (references GatewayClass above) |
| `spec.listeners` | Network listeners for incoming traffic | One listener on port 80 |
| `listeners[].name` | Name of the listener | `http` |
| `listeners[].protocol` | Protocol (HTTP, HTTPS, TCP, etc.) | `HTTP` |
| `listeners[].port` | Port number to listen on | `80` |
| `listeners[].hostname` | Optional: hostname filter | Not set (accepts all) |
| `listeners[].tls` | Optional: TLS configuration | Not configured |

### Listener Types

Your Gateway can have multiple listeners:

**HTTP Listener** (current):
```yaml
- name: http
  protocol: HTTP
  port: 80
```

**HTTPS Listener** (for TLS termination):
```yaml
- name: https
  protocol: HTTPS
  port: 443
  tls:
    mode: Terminate
    certificateRefs:
    - kind: Secret
      name: example-tls-cert
```

**Multiple Hostnames**:
```yaml
- name: api
  protocol: HTTP
  port: 80
  hostname: api.example.com
- name: web
  protocol: HTTP
  port: 80
  hostname: www.example.com
```

### Status

Check your Gateway status:
```bash
kubectl get gateway eg-gateway -n default -o jsonpath='{.status}' | jq
```

**Important Status Conditions**:
- ✅ **Accepted: True** - Gateway configuration is valid
- ⚠️  **Programmed: False** - No external address assigned (expected in minikube without tunnel)
- ✅ **Listener Programmed: True** - Listener is configured in Envoy

**What Envoy Gateway Creates**:

When you create a Gateway, Envoy Gateway automatically creates:
1. **Deployment**: `envoy-default-eg-gateway-*` - The Envoy proxy pods
2. **Service**: `envoy-default-eg-gateway-*` - LoadBalancer service exposing the Gateway

Check these:
```bash
kubectl get svc,deploy -n envoy-gateway-system -l gateway.envoyproxy.io/owning-gateway-name=eg-gateway
```

### Configuration in values.yaml

```yaml
gateway:
  name: eg-gateway
  namespace: default
  gatewayClassName: eg

  listeners:
    - name: http
      protocol: HTTP
      port: 80
    # Add more listeners here
    # - name: https
    #   protocol: HTTPS
    #   port: 443
```

---

## 3. HTTPRoute

**Purpose**: Defines HTTP routing rules that match requests and send them to backend services.

**Scope**: Namespaced

**Analogy**: Like nginx location blocks or Apache VirtualHost directives - defines how to route HTTP requests based on hostname, path, headers, etc.

### Your Configuration

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: backend-route
  namespace: default
spec:
  parentRefs:
  - name: eg-gateway
  hostnames:
  - www.example.com
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /
    backendRefs:
    - name: backend
      port: 3000
```

### Key Fields

| Field | Purpose | Your Value |
|-------|---------|------------|
| `spec.parentRefs` | Which Gateway(s) this route attaches to | `eg-gateway` |
| `spec.hostnames` | Host header must match one of these | `www.example.com` |
| `spec.rules` | Routing rules | One rule matching all paths |
| `rules[].matches` | Match conditions | Path prefix `/` |
| `rules[].backendRefs` | Where to send traffic | `backend` service on port 3000 |

### Match Types

**Path Matching**:

```yaml
# Exact match
- path:
    type: Exact
    value: /api/users

# Prefix match (current)
- path:
    type: PathPrefix
    value: /api

# Regex match
- path:
    type: RegularExpression
    value: /api/v[0-9]+
```

**Header Matching**:

```yaml
- headers:
  - name: x-api-version
    value: v1
  path:
    type: PathPrefix
    value: /
```

**Query Parameter Matching**:

```yaml
- queryParams:
  - name: debug
    value: "true"
  path:
    type: PathPrefix
    value: /
```

**Method Matching**:

```yaml
- method: POST
  path:
    type: Exact
    value: /api/users
```

### Advanced Routing Patterns

**Traffic Splitting** (Canary/Blue-Green):

```yaml
rules:
- matches:
  - path:
      type: PathPrefix
      value: /
  backendRefs:
  - name: backend-v1
    port: 3000
    weight: 90
  - name: backend-v2
    port: 3000
    weight: 10
```

**Host-Based Routing**:

```yaml
# Route 1: API traffic
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: api-route
spec:
  parentRefs:
  - name: eg-gateway
  hostnames:
  - api.example.com
  rules:
  - backendRefs:
    - name: api-service
      port: 8080

---
# Route 2: Web traffic
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: web-route
spec:
  parentRefs:
  - name: eg-gateway
  hostnames:
  - www.example.com
  rules:
  - backendRefs:
    - name: web-service
      port: 80
```

**Path-Based Routing**:

```yaml
rules:
# Route /api/* to API service
- matches:
  - path:
      type: PathPrefix
      value: /api
  backendRefs:
  - name: api-backend
    port: 8080

# Route /admin/* to admin service
- matches:
  - path:
      type: PathPrefix
      value: /admin
  backendRefs:
  - name: admin-backend
    port: 8080

# Route everything else to main app
- matches:
  - path:
      type: PathPrefix
      value: /
  backendRefs:
  - name: main-app
    port: 3000
```

**Request Manipulation** (Envoy Gateway Extension):

```yaml
rules:
- matches:
  - path:
      type: PathPrefix
      value: /api
  filters:
  - type: RequestHeaderModifier
    requestHeaderModifier:
      add:
      - name: X-Custom-Header
        value: custom-value
      remove:
      - X-Internal-Header
  - type: URLRewrite
    urlRewrite:
      path:
        type: ReplacePrefixMatch
        replacePrefixMatch: /v1
  backendRefs:
  - name: api-backend
    port: 8080
```

### Status

Check your HTTPRoute status:
```bash
kubectl get httproute backend-route -n default -o jsonpath='{.status}' | jq
```

**Important Status Conditions**:
- ✅ **Accepted: True** - Route is valid and accepted by Gateway
- ✅ **ResolvedRefs: True** - All backend services exist

**Check Attached Routes**:
```bash
kubectl get gateway eg-gateway -n default -o jsonpath='{.status.listeners[0].attachedRoutes}'
```

### Configuration in values.yaml

```yaml
httpRoute:
  name: backend-route
  namespace: default
  hostnames:
    - "www.example.com"
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /
      backendRefs:
        - name: backend
          port: 3000

# Add more routes
additionalRoutes:
  - name: api-route
    namespace: default
    hostnames:
      - "api.example.com"
    rules:
      - matches:
          - path:
              type: PathPrefix
              value: /
        backendRefs:
          - name: api-backend
            port: 8080
```

---

## How They Work Together

### Request Flow

```
1. Client Request
   ↓
   curl -H "Host: www.example.com" http://GATEWAY_IP/

2. Gateway (eg-gateway)
   ↓
   - Receives request on listener "http" (port 80)
   - Looks for HTTPRoutes attached to this Gateway

3. HTTPRoute (backend-route)
   ↓
   - Matches hostname: www.example.com ✓
   - Matches path: / (prefix) ✓
   - Selects backend: backend:3000

4. Service (backend)
   ↓
   - Load balances to backend pods

5. Pod (backend-xxx)
   ↓
   - Processes request and returns response
```

### Visual Diagram

```
┌─────────────────────────────────────────────────┐
│           GatewayClass: eg                      │
│  (Controller: Envoy Gateway)                    │
└────────────────┬────────────────────────────────┘
                 │
                 │ manages
                 ↓
┌─────────────────────────────────────────────────┐
│         Gateway: eg-gateway                     │
│  Listener: http (port 80)                       │
│  ┌───────────────────────────────────────────┐  │
│  │   Envoy Proxy Deployment                  │  │
│  │   (Auto-created by Envoy Gateway)         │  │
│  └───────────────────────────────────────────┘  │
└────────────────┬────────────────────────────────┘
                 │
                 │ routes attached
                 ↓
┌─────────────────────────────────────────────────┐
│      HTTPRoute: backend-route                   │
│  Hostname: www.example.com                      │
│  Path: / (prefix)                               │
│  Backend: backend:3000                          │
└────────────────┬────────────────────────────────┘
                 │
                 │ routes to
                 ↓
┌─────────────────────────────────────────────────┐
│         Service: backend                        │
│         Type: ClusterIP                         │
│         Port: 3000                              │
└────────────────┬────────────────────────────────┘
                 │
                 │ load balances
                 ↓
┌─────────────────────────────────────────────────┐
│         Pods: backend-xxx                       │
│         (2 replicas)                            │
└─────────────────────────────────────────────────┘
```

---

## Common Operations

### Add HTTPS Support

1. Create TLS certificate secret:
```bash
kubectl create secret tls example-tls-cert \
  --cert=path/to/cert.pem \
  --key=path/to/key.pem \
  -n default
```

2. Update [values.yaml](helm/envoy-gateway-example/values.yaml):
```yaml
gateway:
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

3. Upgrade:
```bash
helm upgrade envoy-gateway-example ./helm/envoy-gateway-example \
  -n envoy-gateway-system
```

### Add New Route

1. Edit [values.yaml](helm/envoy-gateway-example/values.yaml):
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

2. Upgrade the release:
```bash
helm upgrade envoy-gateway-example ./helm/envoy-gateway-example \
  -n envoy-gateway-system
```

### Debug Routing

**Check what routes are attached**:
```bash
kubectl get httproute -n default
kubectl describe httproute backend-route -n default
```

**Check Gateway status**:
```bash
kubectl describe gateway eg-gateway -n default
```

**View Envoy configuration** (advanced):
```bash
kubectl port-forward -n envoy-gateway-system \
  deploy/envoy-gateway 19000:19000

# In another terminal
curl http://localhost:19000/config_dump
```

**Check Envoy logs**:
```bash
kubectl logs -n envoy-gateway-system \
  -l gateway.envoyproxy.io/owning-gateway-name=eg-gateway \
  -c envoy --tail=100
```

---

## Comparison with Ingress API

| Feature | Ingress API | Gateway API |
|---------|-------------|-------------|
| **Routing Granularity** | Basic path/host | Advanced (headers, methods, query params) |
| **TLS Configuration** | Per Ingress | Per Listener |
| **Traffic Splitting** | Via annotations (non-standard) | Native support |
| **Cross-namespace** | Limited | Full support with ReferenceGrant |
| **Protocol Support** | HTTP(S) only | HTTP, HTTPS, TCP, UDP, gRPC |
| **Extensibility** | Annotations (vendor-specific) | Standard extension points |
| **Role Separation** | All in one resource | Separate concerns (Infra vs App teams) |

---

## Best Practices

1. **Separation of Concerns**:
   - Cluster admins manage GatewayClass and Gateway
   - App teams manage HTTPRoute

2. **Namespace Isolation**:
   - Use `allowedRoutes` on listeners to control which namespaces can attach routes
   ```yaml
   listeners:
   - name: http
     port: 80
     protocol: HTTP
     allowedRoutes:
       namespaces:
         from: Selector
         selector:
           matchLabels:
             shared-gateway-access: "true"
   ```

3. **Use Specific Hostname Matching**:
   - Avoid wildcards unless necessary
   - Use specific hostnames for better security

4. **Monitor Status Conditions**:
   - Always check `.status.conditions` on all resources
   - Set up alerts for `Accepted: False` or `Programmed: False`

5. **Version Your Routes**:
   - Use path prefixes for API versions: `/v1/`, `/v2/`
   - Or use separate hostnames: `v1.api.example.com`, `v2.api.example.com`

---

## References

- [Gateway API Documentation](https://gateway-api.sigs.k8s.io/)
- [Envoy Gateway Task Documentation](https://gateway.envoyproxy.io/docs/tasks/)
- [Gateway API Specification](https://gateway-api.sigs.k8s.io/reference/spec/)
- [Envoy Gateway API Reference](https://gateway.envoyproxy.io/docs/api/extension_types/)
