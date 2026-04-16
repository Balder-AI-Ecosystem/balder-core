# JARVIS LAB Docker Image

Build the writable LAB image locally before enabling Docker mode:

```powershell
docker build -t jarvis-lab:latest -f lab/docker/Dockerfile .
```

After the image exists locally, set `config/runtime.json`:

```json
{
  "lab_sandbox_mode": "docker",
  "lab_docker_image": "jarvis-lab:latest"
}
```

Expected readiness checks:

- Docker CLI available
- Docker daemon available
- `jarvis-lab:latest` built locally
- `runtime/state/lab_runtime.json` reports `writable_lab_ready=true`
