# Ingress to Gateway API Migration Guide

This guide helps you migrate from ingress-nginx to Envoy Gateway using the Gateway API.

## Quick Start

### 1. Prerequisites

- Envoy Gateway installed (see [README.md](README.md))
- Gateway and GatewayClass resources created
- Python 3.7+ with `pyyaml` installed

Install dependencies:
```bash
pip3 install pyyaml
```

### 2. Make the script executable

```bash
chmod +x migrate-ingress.py
```

### 3. Preview the migration (dry run)

```bash
# Preview all Ingress resources
./migrate-ingress.py --dry-run

# Preview specific Ingress
./migrate-ingress.py --dry-run --ingress my-app -n my-namespace
```

### 4. Migrate

Choose one of these approaches:

**Option A: Apply directly to cluster**
```bash
./migrate-ingress.py --apply
```

**Option B: Export to files for review**
```bash
./migrate-ingress.py --output-dir ./migrated-resources
# Review the files
kubectl apply -f ./migrated-resources/
```

## Migration Process

### What Gets Migrated

| Ingress Feature | Gateway API Equivalent | Notes |
|----------------|------------------------|-------|
| **Basic routing** | HTTPRoute rules | ✅ Direct mapping |
| **Host-based routing** | HTTPRoute hostnames | ✅ Direct mapping |
| **Path-based routing** | HTTPRoute path matches | ✅ Direct mapping |
| **TLS termination** | Gateway HTTPS listener | ⚠️ Manual configuration needed |
| **Default backend** | HTTPRoute default rule | ✅ Converted to catch-all rule |
| **Path types** | HTTPRoute path types | ✅ Exact → Exact, Prefix → PathPrefix |

### Common Annotations and Their Gateway API Equivalents

#### ✅ Directly Supported

**Rewrite Target**
```yaml
# Ingress annotation
nginx.ingress.kubernetes.io/rewrite-target: /$2

# Gateway API equivalent (in HTTPRoute)
filters:
- type: URLRewrite
  urlRewrite:
    path:
      type: ReplaceFullPath
      replacePrefixMatch: /$2
```

#### ⚠️ Requires Additional Configuration

**CORS**
```yaml
# Ingress annotation
nginx.ingress.kubernetes.io/enable-cors: "true"

# Gateway API equivalent: Use SecurityPolicy (Envoy Gateway extension)
```

Create a SecurityPolicy:
```yaml
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: SecurityPolicy
metadata:
  name: cors-policy
spec:
  targetRef:
    group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: my-route
  cors:
    allowOrigins:
    - "*"
    allowMethods:
    - GET
    - POST
    allowHeaders:
    - "*"
```

**Rate Limiting**
```yaml
# Ingress annotation
nginx.ingress.kubernetes.io/limit-rps: "100"

# Gateway API equivalent: Use BackendTrafficPolicy (Envoy Gateway extension)
```

Create a BackendTrafficPolicy:
```yaml
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: BackendTrafficPolicy
metadata:
  name: ratelimit-policy
spec:
  targetRef:
    group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: my-route
  rateLimit:
    type: Global
    global:
      rules:
      - clientSelectors:
        - {}
        limit:
          requests: 100
          unit: Second
```

**Authentication**
```yaml
# Ingress annotation
nginx.ingress.kubernetes.io/auth-url: https://auth.example.com/verify

# Gateway API equivalent: Use SecurityPolicy with External Authorization
```

Create a SecurityPolicy:
```yaml
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: SecurityPolicy
metadata:
  name: auth-policy
spec:
  targetRef:
    group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: my-route
  extAuth:
    http:
      backendRef:
        name: auth-service
        port: 9000
      path: /verify
```

## Step-by-Step Migration

### Example 1: Basic HTTP Ingress

**Before (Ingress)**:
```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: simple-app
  namespace: default
spec:
  ingressClassName: nginx
  rules:
  - host: app.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: app-service
            port:
              number: 8080
```

**After (HTTPRoute)**:
```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: simple-app
  namespace: default
spec:
  parentRefs:
  - name: eg-gateway
    namespace: default
  hostnames:
  - app.example.com
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /
    backendRefs:
    - name: app-service
      port: 8080
```

**Migration command**:
```bash
./migrate-ingress.py --dry-run --ingress simple-app -n default
./migrate-ingress.py --apply --ingress simple-app -n default
```

### Example 2: Multi-Path Ingress

**Before (Ingress)**:
```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: multi-path-app
  namespace: default
spec:
  ingressClassName: nginx
  rules:
  - host: example.com
    http:
      paths:
      - path: /api
        pathType: Prefix
        backend:
          service:
            name: api-service
            port:
              number: 8080
      - path: /web
        pathType: Prefix
        backend:
          service:
            name: web-service
            port:
              number: 80
```

**After (HTTPRoute)**:
```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: multi-path-app
  namespace: default
spec:
  parentRefs:
  - name: eg-gateway
    namespace: default
  hostnames:
  - example.com
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /api
    backendRefs:
    - name: api-service
      port: 8080
  - matches:
    - path:
        type: PathPrefix
        value: /web
    backendRefs:
    - name: web-service
      port: 80
```

### Example 3: TLS Ingress

**Before (Ingress)**:
```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: tls-app
  namespace: default
spec:
  ingressClassName: nginx
  tls:
  - hosts:
    - secure.example.com
    secretName: tls-secret
  rules:
  - host: secure.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            name: app-service
            port:
              number: 443
```

**After**:

1. **Update Gateway to add HTTPS listener**:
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
  - name: https          # Add this listener
    protocol: HTTPS
    port: 443
    tls:
      mode: Terminate
      certificateRefs:
      - kind: Secret
        name: tls-secret
```

2. **Create HTTPRoute**:
```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: tls-app
  namespace: default
spec:
  parentRefs:
  - name: eg-gateway
    namespace: default
    sectionName: https   # Attach to HTTPS listener
  hostnames:
  - secure.example.com
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /
    backendRefs:
    - name: app-service
      port: 443
```

**Migration steps**:
```bash
# 1. Migrate the Ingress to HTTPRoute
./migrate-ingress.py --output-dir ./migrated --ingress tls-app -n default

# 2. Manually update Gateway to add HTTPS listener
kubectl edit gateway eg-gateway -n default

# 3. Apply the HTTPRoute
kubectl apply -f ./migrated/httproute-default-tls-app.yaml
```

## Testing Your Migration

### 1. Before Migration

Test existing Ingress:
```bash
# Get Ingress IP
INGRESS_IP=$(kubectl get ingress my-app -n default -o jsonpath='{.status.loadBalancer.ingress[0].ip}')

# Test
curl -H "Host: app.example.com" http://$INGRESS_IP/
```

### 2. During Migration (Parallel Running)

Both Ingress and HTTPRoute can coexist:
```bash
# Test via Ingress (old)
curl -H "Host: app.example.com" http://$INGRESS_IP/

# Test via Gateway (new)
GATEWAY_IP=$(kubectl get gateway eg-gateway -n default -o jsonpath='{.status.addresses[0].value}')
curl -H "Host: app.example.com" http://$GATEWAY_IP/
```

### 3. After Migration

Verify HTTPRoute:
```bash
# Check HTTPRoute status
kubectl get httproute my-app -n default
kubectl describe httproute my-app -n default

# Test via Gateway
curl -H "Host: app.example.com" http://$GATEWAY_IP/
```

### 4. Cleanup Old Ingress

Once verified:
```bash
kubectl delete ingress my-app -n default
```

## Troubleshooting

### HTTPRoute Not Working

**Check attachment to Gateway**:
```bash
kubectl get httproute my-route -n default -o jsonpath='{.status.parents[0].conditions}' | jq
```

Look for:
- `Accepted: True`
- `ResolvedRefs: True`

**Check Gateway status**:
```bash
kubectl describe gateway eg-gateway -n default
```

**Check backend service exists**:
```bash
kubectl get svc my-service -n default
```

### Hostname Not Matching

Ensure hostname in HTTPRoute matches the Host header:
```bash
# This will work
curl -H "Host: app.example.com" http://$GATEWAY_IP/

# This won't work if hostname is specified
curl http://$GATEWAY_IP/
```

### Path Not Matching

Check path type and value:
```yaml
# PathPrefix matches /api, /api/, /api/users
- path:
    type: PathPrefix
    value: /api

# Exact only matches /api exactly
- path:
    type: Exact
    value: /api
```

## Advanced Scenarios

### Canary Deployments

**Ingress (with annotations)**:
```yaml
metadata:
  annotations:
    nginx.ingress.kubernetes.io/canary: "true"
    nginx.ingress.kubernetes.io/canary-weight: "20"
```

**Gateway API (native support)**:
```yaml
spec:
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /
    backendRefs:
    - name: app-v1
      port: 8080
      weight: 80
    - name: app-v2-canary
      port: 8080
      weight: 20
```

### Cross-Namespace References

Gateway API supports cross-namespace routing with ReferenceGrant:

```yaml
# In backend namespace
apiVersion: gateway.networking.k8s.io/v1beta1
kind: ReferenceGrant
metadata:
  name: allow-gateway-routes
  namespace: backend-namespace
spec:
  from:
  - group: gateway.networking.k8s.io
    kind: HTTPRoute
    namespace: default
  to:
  - group: ""
    kind: Service
```

## Migration Checklist

- [ ] Install Envoy Gateway
- [ ] Create Gateway and GatewayClass
- [ ] Run migration script in dry-run mode
- [ ] Review generated HTTPRoutes
- [ ] Handle TLS configuration (update Gateway listeners)
- [ ] Configure advanced features (CORS, rate limiting, auth) using Envoy Gateway policies
- [ ] Apply HTTPRoutes to cluster
- [ ] Test both old (Ingress) and new (HTTPRoute) routes in parallel
- [ ] Monitor for issues
- [ ] Update DNS/load balancer to point to new Gateway (if needed)
- [ ] Delete old Ingress resources
- [ ] Remove ingress-nginx if no longer needed

## Reference

- [Gateway API Documentation](https://gateway-api.sigs.k8s.io/)
- [Envoy Gateway Migration Guide](https://gateway.envoyproxy.io/docs/tasks/migration/)
- [Gateway API vs Ingress](https://gateway-api.sigs.k8s.io/concepts/migrating-from-ingress/)
