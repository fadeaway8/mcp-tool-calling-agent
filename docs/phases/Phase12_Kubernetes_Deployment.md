# Phase 12: Kubernetes Deployment (Minikube)

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 12-la namма single-container Docker setup-ஐ, **Kubernetes** (local Minikube cluster) vaзhi orchestrate பண்ணும்படி extend பண்ணோம் — self-healing, health checks, and production-style deployment patterns கிடைக்க.

1. **Minikube + kubectl** install பண்ணி, local single-node cluster start பண்ணோம் (`minikube start --driver=docker`)
2. **K8s Secret** create பண்ணோம் (`kubectl create secret generic agent-secrets --from-env-file=.env`) — API keys, tokens securely store பண்ண, YAML file-ல plain-text-ஆ எழுதாம
3. **`k8s/configmap.yaml`** create பண்ணோம் — non-sensitive config (`OLLAMA_HOST_OVERRIDE` → `host.minikube.internal`)
4. **`k8s/deployment.yaml`** create பண்ணோம் — replicas, resource limits/requests, liveness/readiness probes (health checks) define பண்ணி
5. **`k8s/service.yaml`** create பண்ணோம் — pods-ஐ stable network address-ஆ expose பண்ண
6. **Docker image-ஐ Minikube-க்குள்ள build பண்ணி** deploy பண்ணோம் — konjum troubleshooting-க்கு apparம், `minikube image build` (direct approach) mostly reliable-ஆ இருந்தது
7. Deployment apply பண்ணி, pod status "Running" ஆக மாறுтா nு verify பண்ணி, `kubectl logs` vaзhi முழு agent flow (file tool + SQL tool, host Ollama connectivity) container-க்குள்ள Kubernetes pod-ஆ correctly வேலை பண்ணுтா nு confirm பண்ணோம்

**Concept Recap (Analogy):** Docker container ஒரே "van". Kubernetes idha manage பண்ணும் "fleet manager" — van crash aаана automatic-ஆ புது ஒண்ணு start பண்ணும் (self-healing via Deployment), traffic increase aаана more vans run பண்ணும் (replicas/scaling), and ella vans-க்கும் ஒரே "phone number" (Service) வேலை பண்ணும் — vans மாறினாலும் address maроadhu.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `'minikube' is not recognized as an internal or external command`

**Root Cause:** `kubectl` install aагி இருந்தது, aana **Minikube (the cluster itself) install ஆகவே இல்ல**. `kubectl` client tool மட்டும் — adhуக்கு connect பண்ண ஒரு **running cluster** வேணும், Minikube dhaan அந்த cluster-ஐ create பண்ணும்.

**Analogy:** Phone (kubectl) இருக்கு, aana call பண்ண network tower (Minikube cluster) இல்ல.

**Fix:** Minikube binary download பண்ணி (`minikube-windows-amd64.exe`), System PATH-ல add பண்ணி, fresh terminal-ல verify பண்ணோம் (idhே Node.js PATH issue-க்கு pண்ண fix pattern-ஐ reuse பண்ணோம்).

---

### Error 2: `ErrImageNeverPull` — Pod status stuck, image "not found"

**Root Cause:** `deployment.yaml`-ல `imagePullPolicy: Never` set பண்ணியிருந்தோம் (internet-ல இருந்து image download பண்ண வேண்டாம் nு) — aana namма Docker image, **host machine's Docker daemon-ல** build aагி இருந்தது, **Minikube's internal (separate) Docker daemon-ல இல்ல**. Kubernetes local-ஆ image-ஐ தேடி காணல.

**Analogy:** Recipe book-ல "இந்த dish cook பண்ணு" nு சொல்லிருக்கோம், aana andha dish வேற kitchen-ல இருக்கு, இந்த kitchen-ல இல்ல.

**Fix (Attempt 1 - partial):** `minikube -p minikube docker-env --shell powershell | Invoke-Expression` (PowerShell-ல மட்டும் வேலை பண்ணும், CMD-ல `Invoke-Expression` recognize aаகாது) vaзhi terminal-ஐ Minikube's Docker daemon-கு "point" பண்ணி, appuram `docker build` run பண்ணோம்.

**Issue continued:** Image `docker images` list-ல kaанினாலும், சில நேரம் kubelet அதை access பண்ண முடியாதது — Docker Desktop-oda newer containerd image store feature-ஓட compatibility issue-ஆக இருக்கலாம்.

**Fix (Final, Reliable Approach):**
```cmd
minikube image build -t mcp-tool-calling-agent-agent:latest -f Dockerfile .
```
Idhு `docker-env` pointing complexity-ஐ முழுசா bypass பண்ணி, **Minikube-கே directly image build பண்ணும்படி** சொல்றது — idhு consistently reliable-ஆ இருந்தது.

**📌 Future Reference:** Windows Docker Desktop + Minikube combination-ல, `minikube image build` command dhaan `docker build` + `docker-env` pointing vіда more reliable. Idha default approach-ஆ use பண்ணலாம்.

---

### Error 3: `Unable to connect to the server: dial tcp 127.0.0.1:xxxxx: connectex: No connection could be made`

**Root Cause:** Minikube cluster itself **"Stopped"** state-ல போயிருந்தது (system idle/resource constraints காரணமா) — `kubectl` எந்த cluster-ஓடும் connect பண்ண முடியல.

**Analogy:** Network tower (Minikube) itself shut down aаyíруக்கு — phone call பண்ண முடியாது.

**Fix:**
```cmd
minikube status
minikube start
kubectl get nodes
```
Cluster restart aагின apparம், node "Ready" ஆனதும் தொடர்ந்தோம்.

**⚠️ Important side-effect:** Minikube cluster restart aагும்போது, **previously built images lost aагும்** (Minikube's internal Docker fresh-ஆ start aагுтул்). Adhуனா cluster restart aагின ஒவ்வொரு முறையும், `minikube image build` **மறுபடியும்** run பண்ணனும்.

---

## 3. Final Working Code

### `k8s/configmap.yaml`

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: agent-config
data:
  OLLAMA_HOST_OVERRIDE: "http://host.minikube.internal:11434"
```

### `k8s/deployment.yaml`

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mcp-agent-deployment
  labels:
    app: mcp-agent
spec:
  replicas: 1
  selector:
    matchLabels:
      app: mcp-agent
  template:
    metadata:
      labels:
        app: mcp-agent
    spec:
      containers:
        - name: mcp-agent
          image: mcp-tool-calling-agent-agent:latest
          imagePullPolicy: Never   # use the local image built via Minikube's Docker
          ports:
            - containerPort: 8000
          envFrom:
            - secretRef:
                name: agent-secrets
            - configMapRef:
                name: agent-config
          resources:
            requests:
              memory: "256Mi"
              cpu: "250m"
            limits:
              memory: "512Mi"
              cpu: "500m"
          livenessProbe:
            httpGet:
              path: /metrics
              port: 8000
            initialDelaySeconds: 15
            periodSeconds: 20
          readinessProbe:
            httpGet:
              path: /metrics
              port: 8000
            initialDelaySeconds: 10
            periodSeconds: 10
```

### `k8s/service.yaml`

```yaml
apiVersion: v1
kind: Service
metadata:
  name: mcp-agent-service
spec:
  selector:
    app: mcp-agent
  ports:
    - protocol: TCP
      port: 8000
      targetPort: 8000
  type: ClusterIP
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Install and start Minikube
minikube version
minikube start --driver=docker
kubectl get nodes

:: Create the Secret (from .env, not committed to git)
kubectl create secret generic agent-secrets --from-env-file=.env
kubectl get secrets

:: Create manifest files
mkdir k8s
type nul > k8s\configmap.yaml
type nul > k8s\deployment.yaml
type nul > k8s\service.yaml
notepad k8s\configmap.yaml
notepad k8s\deployment.yaml
notepad k8s\service.yaml

:: Build the image directly into Minikube (reliable approach on Windows)
minikube image build -t mcp-tool-calling-agent-agent:latest -f Dockerfile .
minikube image ls | findstr mcp-tool

:: Deploy
kubectl apply -f k8s\configmap.yaml
kubectl apply -f k8s\deployment.yaml
kubectl apply -f k8s\service.yaml

:: Verify
kubectl get pods
kubectl logs -f deployment/mcp-agent-deployment

:: If cluster was restarted, images are lost - rebuild:
:: minikube image build -t mcp-tool-calling-agent-agent:latest -f Dockerfile .
:: kubectl delete pod -l app=mcp-agent

:: Access metrics
kubectl port-forward service/mcp-agent-service 8000:8000
:: then visit http://localhost:8000/metrics
```

---

## 5. Verified Output

```
{"asctime": "...", "levelname": "INFO", "name": "agent", "request_id": "f406d925", "message": "server_connected", "server_name": "sql-server", "tool_count": 1}
{"asctime": "...", "levelname": "INFO", "name": "agent", "request_id": "f406d925", "message": "tool_call_success", "tool_name": "read_file", "server_name": "file-server", "duration_seconds": 0.049}
{"asctime": "...", "levelname": "INFO", "name": "agent", "request_id": "f406d925", "message": "request_completed"}

[Result for read_file]: Hello MCP World
Agent: The content of the file 'test.txt' is: Hello MCP World

[Result for run_query]: COUNT(*)
3
Agent: The database contains 3 employees.

[Metrics server still running - visit http://localhost:8000/metrics to view]
```

✅ Confirmed: The full agent runs correctly as a Kubernetes Pod inside Minikube — connects to all 4 MCP servers, successfully calls tools (file read, SQL query), reaches Ollama on the host machine via `host.minikube.internal`, and exposes Prometheus metrics — all orchestrated by Kubernetes rather than manually via `docker compose`.

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **Minikube's internal Docker daemon is separate from the host's Docker Desktop.** Images built normally (`docker build`) on the host are invisible to Kubernetes unless explicitly built into or loaded into Minikube's environment. `minikube image build` is the most reliable way to do this on Windows.
- ⚠️ **Restarting the Minikube cluster clears previously built images.** After any `minikube stop`/`start` cycle (or system reboot), rebuild the image with `minikube image build` before redeploying, or pods will show `ErrImageNeverPull`.
- ✅ **`kubectl create secret --from-env-file=.env`** is the correct way to get secrets into the cluster without ever writing them in a YAML file (which could accidentally get committed to git). The Secret is stored base64-encoded in the cluster itself.
- ✅ **`livenessProbe` and `readinessProbe`** both point at the `/metrics` endpoint (Phase 8's Prometheus server) — a convenient existing HTTP endpoint to verify the container is alive and ready without adding a dedicated health-check route.
- ✅ **`envFrom: secretRef / configMapRef`** injects *all* keys from the Secret and ConfigMap as environment variables automatically — no need to list each key individually in the Deployment spec.
- 📌 **Production difference to note:** in a real cloud Kubernetes cluster (EKS/GKE/AKS), images are pulled from a container registry (not built locally into the cluster), and `imagePullPolicy: Never` would not apply — this local-Minikube workaround is specific to local development.
- 📌 **`replicas: 1`** was used for simplicity in this phase — increasing this (e.g., to 3) is how horizontal scaling would begin, though our current architecture (stdio-based MCP servers bundled in one container, in-memory rate limiter) would need adjustments (see Phase 13) before true multi-replica scaling makes sense.

---

## 7. Next Phase

**Phase 13:** Advanced Scaling with Redis/RabbitMQ/Kafka — namма current in-memory rate limiter (Phase 9) and stdio-based single-container architecture (Phase 5/11) work well for a single instance, but won't correctly share state across multiple replicas. Phase 13-ல queue-based architecture and shared state (Redis) explore பண்ணுவோம், namма agent-ஐ true multi-instance scaling-க்கு தயார் பண்ண.
