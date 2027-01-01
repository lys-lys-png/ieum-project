# Cognito HTTPS egress draft

This local overlay extends gpu-hyperv. The active Argo CD application still
uses cpu-hyperv. The overlay only adds B-owned infrastructure and two UI
deployment environment variables. It carries no authentication credentials.

## Network boundary

- The UI connects to the in-cluster proxy on TCP 3128. Existing DNS and
  Gateway rules remain inherited. The proxy accepts connections from app/ui.
- Squid allows exact CONNECT authorities for the observed Cognito issuer and
  user-pool domain on port 443. The UI keeps end-to-end TLS verification.
- Calico limits the proxy to public IPv4 TCP 443. The global app DNS rule
  still provides CoreDNS. Squid enforces the hostnames at the CONNECT layer.
  This does not filter decrypted HTTPS paths.

## Checks before deployment

Render locally with kubectl kustomize k8s/overlays/gpu-hyperv-cognito-draft.
The proxy uses the tested Canonical Squid linux/amd64 image digest pinned
in proxy.yaml.

    docker.io/ubuntu/squid@sha256:d947886628a53acb052491c74f0ec05e0234e8c7758e0f2a0181eae8d6c12b00

The isolated startup test validated the config and TCP port 3128 with
the ICMP pinger disabled.

After deployment approval, verify discovery, issuer JWKS and the hosted
Cognito token endpoint through the proxy. Confirm the proxy rejects a
different hostname and that the UI's direct external HTTPS still fails.
Check the existing UI-to-Gateway route, then have the user sign in with
the test account. Request separate approval before uploading the PDF.

Roll back by restoring the previously working GPU overlay without the UI
proxy environment patch, checking UI and Gateway health, then removing
only the proxy resources. Coordinate the Argo source before syncing.
