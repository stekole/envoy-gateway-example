# Ingress Examples for Migration Testing

This directory contains example Ingress resources that can be used to test the migration script.

## Examples

1. **[01-simple-ingress.yaml](01-simple-ingress.yaml)** - Basic HTTP ingress
2. **[02-multi-path-ingress.yaml](02-multi-path-ingress.yaml)** - Multiple paths to different services
3. **[03-tls-ingress.yaml](03-tls-ingress.yaml)** - HTTPS/TLS configuration
4. **[04-rewrite-ingress.yaml](04-rewrite-ingress.yaml)** - URL rewriting
5. **[05-annotated-ingress.yaml](05-annotated-ingress.yaml)** - Common nginx annotations

## Testing the Migration

### 1. Apply Example Ingresses

```bash
# Apply all examples
kubectl apply -f examples/ingress-samples/

# Or apply individually
kubectl apply -f examples/ingress-samples/01-simple-ingress.yaml
```

### 2. Run Migration in Dry-Run Mode

```bash
# Preview all migrations
./migrate-ingress.py --dry-run

# Preview specific ingress
./migrate-ingress.py --dry-run --ingress simple-app -n default
```

### 3. Export to Files

```bash
# Export all to files for review
./migrate-ingress.py --output-dir ./migrated-examples

# Review the generated files
ls -la migrated-examples/
cat migrated-examples/httproute-default-simple-app.yaml
```

### 4. Apply Migrated Resources

```bash
# Apply all migrated resources
kubectl apply -f ./migrated-examples/

# Or apply individually
kubectl apply -f ./migrated-examples/httproute-default-simple-app.yaml
```

### 5. Test the Routes

```bash
# Get gateway service
export GATEWAY_SVC=$(kubectl get svc -n envoy-gateway-system \
  -l gateway.envoyproxy.io/owning-gateway-name=eg-gateway \
  -o jsonpath='{.items[0].metadata.name}')

# Port forward
kubectl port-forward -n envoy-gateway-system svc/$GATEWAY_SVC 8080:80

# In another terminal, test
curl -H "Host: app.example.com" http://localhost:8080/
curl -H "Host: example.com" http://localhost:8080/api
curl -H "Host: example.com" http://localhost:8080/web
```

## Notes

- These examples use the `backend` service from the main deployment
- For multi-path examples, you would need to create the additional services (`api-service`, `web-service`, etc.)
- TLS examples require creating a TLS secret first
- Annotated ingresses will generate warnings about features that need manual configuration in Gateway API

## Creating Test Services

If you want to test multi-path routing, create additional services:

```bash
# Create API service (copy of backend)
kubectl create deployment api-service --image=gcr.io/k8s-staging-gateway-api/echo-basic:v20231214-v1.0.0-140-gf544a46e
kubectl expose deployment api-service --port=8080 --target-port=3000

# Create web service (copy of backend)
kubectl create deployment web-service --image=gcr.io/k8s-staging-gateway-api/echo-basic:v20231214-v1.0.0-140-gf544a46e
kubectl expose deployment web-service --port=80 --target-port=3000
```

## Cleanup

```bash
# Remove example ingresses
kubectl delete -f examples/ingress-samples/

# Remove migrated HTTPRoutes
kubectl delete -f ./migrated-examples/

# Remove test services
kubectl delete deployment,service api-service web-service
```
