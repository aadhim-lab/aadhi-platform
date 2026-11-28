# Deployment plan (not yet executable)
VPS 1: gateway and web; VPS 2: retain Ollama; VPS 3: factory and orchestration; VPS 4: runtime; VPS 5: data and control. Verify existing workloads before installation. Use private encrypted networking, no public database or Ollama port. DNS changes only after health checks. Do not commit credentials or private keys.
Run bash scripts/preflight.sh on each host before deployment. Review output for sensitive details before sharing. Production deployment is blocked until implementation, security validation and recovery testing are complete.
