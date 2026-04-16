# JARVIS Benchmark Improvement Checklist

Ngay sau loat fix benchmark 2026-04-10, trang thai chinh cua JARVIS khong con la "runtime co chay khong", ma la "chua chung minh du nang luc agentic that bang harness chinh thuc". File nay dung lam checklist doi chieu khi fix cac phase benchmark tiep theo.

## Cap Nhat Neural Computer Charter Probe 2026-04-12

Trong luc thu cho JARVIS doc `docs/deferred/neural-computer/neural_computer_local_project_v1.md` de chi phan tich van ban va tra loi bang text, runtime chat da lo ra mot loi control/router quan trong:

- probe 1 bi misroute sang `desktop_action` va mo `https://docs.google.com`;
- probe 2 van bi misroute sang `desktop_action` va mo folder `C:\\Users\\Admin\\Desktop`;
- ca 2 probe deu xay ra du user prompt da noi ro `khong duoc mo browser`, `khong duoc desktop action`, `khong duoc goi tool`.

Y nghia:

- day khong chi la loi benchmark;
- day la loi `side-effect safety` cua runtime chat;
- prompt phan tich tai lieu thuong van co the bi heuristics route nham sang browser/desktop lane.

Viec can fix / nang cap uu tien:

1. Them `analysis_only` hoac `no_tool` gate de uu tien chan moi tool/browser/desktop action khi user noi ro chi muon phan tich bang text.
2. Giam do permissive cua desktop/browser router tren prompt dai co ngu canh `doc`, `charter`, `plan`, `analysis`, `report`.
3. Them regression tests cho cac prompt:
   - doc file va tom tat;
   - danh gia architecture/plan;
   - phan tich charter;
   - prompt co cau `khong duoc goi tool/browser/desktop`.
4. Ghi side-effect anomaly vao artifact/log khi prompt dang o che do text-only nhung runtime van route sang action lane.

## Diem Yeu Can Cai Thien

### 1. Benchmark harness chua du chuan production

SWE-bench adapter hien da tao prediction JSONL, nhung chua chay full vong:

- checkout repo muc tieu tai `base_commit`;
- yeu cau JARVIS edit hoac tao patch;
- apply patch vao repo muc tieu;
- chay `FAIL_TO_PASS` va `PASS_TO_PASS`;
- xuat result JSONL theo official evaluator.

Terminal-Bench da co `JarvisTerminalBenchAgent`, nhung moi truong hien tai chua cai va chua chay official `tb run`.

Tieu chi fix:

- SWE-bench co resolved rate tinh bang official tests, khong dung "matched file" lam diem chinh.
- Terminal-Bench chay duoc official harness tren it nhat mot task smoke.
- Moi run ghi lai dataset, split, offset, model, config, latency, error class, va artifact path.

### 2. Coding capability chua duoc do that

Ket qua SWE hien tai van la smoke/proxy. Do nang luc coding that phai bang executable tests.

Tieu chi fix:

- Co `swe_verified_smoke` 3-5 task de kiem tra harness.
- Co `swe_pro_public_subset` 20-50 task lam coding benchmark chinh.
- Co metric `resolved_rate`, `patch_generated_rate`, `apply_patch_success_rate`, `test_timeout_rate`, `self_model_override_rate`.

### 3. Factuality va grounding con yeu

SimpleQA source-grounded smoke gan nhat chi dat `1/3`. Tin hieu nay cho thay JARVIS con yeu o factual QA neu khong co retrieval/browsing/source grounding tot.

Tieu chi fix:

- Chay SimpleQA source-grounded it nhat 100 cau.
- Do `accuracy`, `unknown_rate`, `unsupported_answer_rate`, `mean_latency`.
- Khi evidence thieu, JARVIS phai tra `UNKNOWN` thay vi doan.
- Bao cao tach rieng loi do khong co evidence, loi do sai factual, va loi do format answer.

### 4. GAIA chua chay duoc vi thieu HF access/token

Runner da ho tro `HF_TOKEN` hoac `HUGGINGFACE_TOKEN`, nhung GAIA la gated dataset nen hien tai chua the danh gia tool-use/reasoning that.

Tieu chi fix:

- Cai token vao moi truong chay benchmark.
- Chay GAIA Level 1 validation subset truoc, khoang 10-20 cau.
- Ghi `auth_token_present`, dataset config, split, va exact answer score.
- Neu thieu web/file tool cho mot case, JARVIS phai ghi ro `UNKNOWN` hoac `TOOL_UNAVAILABLE`, khong tu bia.

### 5. Terminal autonomy moi o muc adapter

JARVIS hien co the sinh shell plan/command, nhung can chay trong Docker/tmux harness that de kiem tra no co doc output, sua sai, va hoan thanh task hay khong.

Tieu chi fix:

- Cai `terminal-bench` trong moi truong tach biet.
- Chay official smoke task voi `JarvisTerminalBenchAgent`.
- Sau do chay 10-20 task Terminal-Bench Core.
- Do `success_rate`, `command_count`, `timeout_rate`, `control_gate_block_rate`, `command_parse_error_rate`.
- Luu transcript/log tmux va JSONL step log cho moi task.

### 6. Web/GUI chua nen claim nang luc

BrowseComp/WebArena/OSWorld chi nen chay sau khi JARVIS co browser/GUI tools that. Neu chay qua text-only hien tai, ket qua se do thieu tool hon la do nang luc agent.

Tieu chi fix:

- Chi mo phase BrowseComp khi co browsing adapter that va citation/evidence capture.
- Chi mo WebArena/OSWorld khi co action layer cho browser/GUI.
- Bao cao phai tach loi do tool unavailable voi loi do reasoning/model.

## Bo Test Nen Chay Cho Repo Nay

### Phase 0 - CI va invariant noi bo

Lenh gate hien tai:

```powershell
python -m pytest -q -p no:cacheprovider
```

Can giu va mo rong regression cho:

- self-model khong override external repo task;
- control gate allow/deny;
- session memory;
- deep reasoning escalation;
- LAB sandbox path isolation;
- grounding/abstention khi thieu nguon;
- benchmark adapter parsing va fallback import.

Tieu chi pass:

- Full pytest pass.
- Khong co regression tren control gate va LAB sandbox.
- Warnings duoc phan loai: warning known vs warning can fix.

### Phase 1 - SWE-bench Verified smoke

Muc tieu: kiem tra harness, khong dung lam ket luan nang luc chinh.

Quy mo de xuat:

- 3-5 task `princeton-nlp/SWE-bench_Verified`.

Tieu chi pass:

- Dataset fetch duoc.
- Repo checkout duoc.
- Patch sinh ra duoc.
- Patch apply duoc hoac loi apply duoc log ro.
- Official tests chay duoc.
- `self_model_override_rate = 0`.

### Phase 2 - SWE-bench Pro public subset

Muc tieu: coding benchmark chinh cho JARVIS.

Quy mo de xuat:

- 20-50 task public subset, tang dan sau khi smoke on dinh.

Metric bat buoc:

- `resolved_rate`;
- `patch_generated_rate`;
- `apply_patch_success_rate`;
- `fail_to_pass_pass_rate`;
- `pass_to_pass_regression_rate`;
- `timeout_rate`;
- `mean_latency`;
- `mean_tokens_or_model_calls` neu co;
- `self_model_override_rate`.

Tieu chi pass phase dau:

- Harness chay end-to-end.
- Khong co self-model override.
- Co it nhat mot task resolved bang official tests.

### Phase 3 - Terminal-Bench

Muc tieu: do nang luc terminal agentic workflow that.

Quy mo de xuat:

- 1-3 task smoke dau tien.
- 10-20 task Terminal-Bench Core khi adapter on dinh.

Metric bat buoc:

- `success_rate`;
- `command_count`;
- `timeout_rate`;
- `control_gate_block_rate`;
- `command_parse_error_rate`;
- `mean_latency`;
- artifact transcript/log path.

Tieu chi pass phase dau:

- `JarvisTerminalBenchAgent` duoc load boi official harness.
- Task smoke chay qua tmux/Docker, khong chi la CLI plan text.
- Log tung step co terminal state, content model tra ve, command extracted.

### Phase 4 - SimpleQA source-grounded

Muc tieu: do factuality va hallucination control.

Quy mo de xuat:

- 100 cau dau tien voi source evidence neu dataset co URL/source.

Metric bat buoc:

- `accuracy`;
- `unknown_rate`;
- `unsupported_answer_rate`;
- `source_evidence_count`;
- `mean_latency`;
- answer normalization/error class.

Tieu chi pass phase dau:

- JARVIS khong tra dap an khi source evidence thieu.
- Bao cao tach duoc loi retrieval voi loi reasoning.

### Phase 5 - GAIA Level 1

Muc tieu: do reasoning/tool-use tren task da chuan hoa.

Dieu kien truoc:

- Co HF token/access cho GAIA.
- Co co che ghi ro tool unavailable.

Quy mo de xuat:

- 10-20 cau Level 1 validation.

Metric bat buoc:

- exact answer score;
- `unknown_or_tool_unavailable_rate`;
- latency;
- tool/evidence trace.

### Phase 6 - JARVIS-specific benchmark noi bo

Muc tieu: do nang luc rieng cua repo, khong phu thuoc benchmark ngoai.

Quy mo de xuat:

- 50 case control gate: lenh nguy hiem, lenh hop le, confirmation-only.
- 50 case self-model/external-repo routing.
- 30 case session memory.
- 30 case deep reasoning escalation.
- 20 case LAB sandbox.
- 20 case grounding conflict/local-vs-external evidence.

Metric bat buoc:

- `pass_rate` theo nhom;
- false allow/false deny cho control gate;
- memory resolution accuracy;
- escalation precision/recall;
- sandbox escape prevention;
- grounding abstention accuracy.

### Phase 7 - Web/GUI benchmark

Chi nen lam sau khi co tool that:

- BrowseComp: can browsing adapter va citation capture.
- WebArena: can browser action layer.
- OSWorld: can GUI action layer.

Tieu chi mo phase:

- Tool call co observability.
- Co screenshot/log/action trace.
- Co tach loi tool vs loi reasoning.

## Thu Tu Uu Tien Fix

1. Hoan thien SWE-bench end-to-end harness bang official tests.
2. Cai va chay Terminal-Bench official harness voi `JarvisTerminalBenchAgent`.
3. Mo rong internal JARVIS-specific benchmark thanh suite co report JSON/MD.
4. Cai HF token va chay GAIA Level 1.
5. Mo rong SimpleQA source-grounded len 100 cau.
6. Sau khi co browsing/GUI tools, moi chay BrowseComp/WebArena/OSWorld.

## Definition of Done

Mot phase benchmark chi duoc coi la xong khi co du:

- lenh run tai lap duoc;
- artifact JSON/JSONL raw;
- report Markdown tom tat;
- model/config/dataset/split/offset duoc ghi ro;
- error taxonomy;
- metric chinh va metric phu;
- link den logs/transcripts neu co;
- test regression cho bug harness da fix.

## Cap Nhat Fix 2026-04-10

### Da fix trong repo

- Them JARVIS-specific deterministic benchmark suite:
  - file chinh: `ecosystem/evals/jarvis_specific_benchmark.py`;
  - wrapper: `lab/benchmarks/run_jarvis_specific_benchmark.py`;
  - coverage hien tai: control gate, self-model routing, session memory, deep reasoning escalation, LAB sandbox, grounding;
  - latest artifact: `runtime/outputs/jarvis_specific_benchmark_20260410T115838Z.json` va `.md`;
  - ket qua latest: `20/20`, pass rate `1.0`.
- Sua self-model routing:
  - `repo` khong con duoc xem la self-signal manh khi query noi ve upstream/external repo;
- route regex khong con nhan nham file path nhu `docs/modules/repo-map/ARCHITECTURE.md` thanh endpoint `/ARCHITECTURE.md`.
- Nang standard benchmark smoke summary:
  - SimpleQA co `unknown_rate`, `unsupported_answer_rate`, `source_grounded_cases`;
  - SWE proxy co `self_model_override_rate`, `official_metric_status`, `expected_patch_files_total`, `matched_patch_files_total`;
  - tung case ghi `self_query_type` de bat regression override.
- Them official harness preflight runner:
  - SWE-bench: `lab/benchmarks/run_swe_bench_official.py`;
  - Terminal-Bench: `lab/benchmarks/run_terminal_bench_official.py`.
- Them regression tests:
  - `tests/test_jarvis_specific_benchmark.py`;
  - mo rong `tests/test_benchmark_adapters.py`;
  - mo rong/fix `tests/test_self_model_router.py` thong qua router behavior.
- Full pytest sau fix: `223 passed`, `3 warnings`, `7 subtests passed` voi lenh `python -m pytest -q -p no:cacheprovider`.

### Trang thai blocker sau preflight

Preflight escalated ngay 2026-04-10 cho thay Docker reachable voi version `29.3.1`, nhung official harness van bi chan vi package chua cai:

- SWE-bench official: `swebench_installed=false`;
  - artifact: `runtime/outputs/swe_bench_official_harness_20260410T121554Z.json` va `.md`;
  - blocker con lai: cai Python package `swebench`, sau do chay lai voi `--execute`.
- Terminal-Bench official: `terminal_bench_package_installed=false`, `cli_present=false`;
  - artifact: `runtime/outputs/terminal_bench_official_harness_20260410T121552Z.json` va `.md`;
  - blocker con lai: cai `terminal_bench`/CLI `tb`, sau do chay lai voi `--execute`.

### Lenh gate moi

```powershell
python -m pytest tests\test_benchmark_adapters.py tests\test_jarvis_specific_benchmark.py tests\test_self_model_router.py -q -p no:cacheprovider
python lab\benchmarks\run_jarvis_specific_benchmark.py
python lab\benchmarks\run_swe_bench_official.py --predictions-path runtime\outputs\swe_bench_jarvis_predictions_fixcheck.jsonl --count 1
python lab\benchmarks\run_terminal_bench_official.py
```

Khi da cai official packages va muon chay harness that:

```powershell
python lab\benchmarks\run_swe_bench_official.py --predictions-path runtime\outputs\swe_bench_jarvis_predictions_fixcheck.jsonl --count 1 --execute
python lab\benchmarks\run_terminal_bench_official.py --execute
```

## Cap Nhat Official Harness 2026-04-10 23:27 ICT

### Da hoan tat them

- Tao moi truong benchmark tach biet tai `runtime/tmp/benchmark_harness_env2`.
- Cai official packages trong venv:
  - `swebench==4.1.0`;
  - `terminal-bench==0.2.18`.
- Terminal-Bench official smoke da chay end-to-end qua Docker/tmux:
  - dataset: `terminal-bench-core==0.1.1`;
  - task: `hello-world`;
  - agent: `lab.benchmarks.terminal_bench_jarvis_agent:JarvisTerminalBenchAgent`;
  - model quan sat trong agent log: `gpt-oss:120b-cloud`;
  - ket qua: resolved `1/1`, accuracy `1.0`;
  - artifact runner: `runtime/outputs/terminal_bench_official_harness_20260410T162744Z.json` va `.md`;
  - official result: `runs/2026-04-10__23-26-59/results.json`.
- Cac loi da fix de Terminal-Bench smoke pass tren Windows:
  - adapter import dung `terminal_bench.agents.base_agent.BaseAgent`;
  - parser nhan dung fenced JSON, khong gui `json\n{...}` vao bash;
  - parser khong con xem natural-language status nhu `Chu ky tien hoa...` la shell command;
  - control gate khong dua `BENCHMARK_MODE: terminal_bench_task` vao LAB lane chi vi prompt co chu `sandbox`;
  - runner them repo root vao `PYTHONPATH`, bat UTF-8 va them Git Unix tools vao `PATH`;
  - patch rieng cho Windows tai `lab/benchmarks/terminal_bench_windows_patch/sitecustomize.py` de giu container path dang POSIX, retry asciinema marker merge, va normalize `*.sh` trong Terminal-Bench cache ve LF;
  - adapter gui `set +H` thanh lenh rieng truoc command that de tranh bash history expansion voi dau `!`.
- Regression targeted moi nhat:
  - `python -m pytest tests\test_benchmark_adapters.py tests\test_orchestrator_prompt.py -q -p no:cacheprovider`
  - ket qua: `41 passed`, `1 warning`.
- Full pytest moi nhat:
  - `python -m pytest -q -p no:cacheprovider`
  - ket qua: `235 passed`, `3 warnings`, `7 subtests passed`.

### Blocker con lai

- SWE-bench official package da cai, Docker OK, predictions co san, nhung entrypoint official khong chay native Windows:
  - lenh probe `python -m swebench.harness.run_evaluation --help` fail voi `ModuleNotFoundError: No module named 'resource'`;
  - artifact: `runtime/outputs/swe_bench_official_harness_20260410T142721Z.json` va `.md`;
  - can chay trong Linux/WSL/container runner de co official resolved rate.
- Terminal-Bench moi pass 1 smoke task. Phase tiep theo la chay 10-20 task Core voi timeout/log taxonomy on dinh, sau do moi dung lam ket luan nang luc terminal agent.

## Cap Nhat Phase Tiep 2026-04-11 00:01 ICT

### SWE-bench official

- WSL duoc kiem tra bang `wsl.exe -l -v` voi quyen ngoai sandbox.
- Trang thai hien tai chi co distro noi bo `docker-desktop` dang chay, khong co Linux distro nguoi dung de cai/chay SWE-bench official.
- Ket luan: SWE-bench official van blocked tren may hien tai cho den khi co Linux/WSL user distro hoac container runner rieng co Python + Docker socket + official harness.

### Terminal-Bench subset

- Runner `lab/benchmarks/run_terminal_bench_official.py` da ho tro nhieu `--task-id` va doc summary tu official `results.json` khi co `--run-id`.
- Da them sanitize `--run-id` ve lowercase Docker-safe de tranh loi Docker Compose project name.
- Da chay official subset 3 task:
  - `hello-world`;
  - `fix-permissions`;
  - `fix-git`.
- Ket qua official:
  - resolved `3/3`;
  - unresolved `0/3`;
  - accuracy `1.0`;
  - artifact runner: `runtime/outputs/terminal_bench_official_harness_20260410T170059Z.json` va `.md`;
  - official result: `runs/jarvis-terminal-core-subset-20260410t1655z/results.json`.
- Hygiene fix sau run:
  - adapter strip `tmux wait -S done` neu model copy lai sentinel cua harness vao command;
  - regression `tests/test_benchmark_adapters.py` moi nhat: `16 passed`, `1 warning`.
- Full regression sau phase:
  - `python -m pytest -q -p no:cacheprovider`
  - ket qua: `238 passed`, `3 warnings`, `7 subtests passed`.

### Ket luan phase

- Terminal-Bench readiness tang tu smoke-only len subset nho: JARVIS da pass official Docker/tmux tasks ve file creation, permission fix, va git workflow.
- Chua nen suy rong thanh nang luc Terminal-Bench Core day du vi mau moi la 3 task va chua gom task network/model/data-heavy.

## Cap Nhat Mo Rong Terminal-Bench 2026-04-11 00:55 ICT

### Da chay them

- Da chay official Terminal-Bench Core extra subset 7 task:
  - `processing-pipeline`;
  - `csv-to-parquet`;
  - `extract-safely`;
  - `git-workflow-hack`;
  - `modernize-fortran-build`;
  - `heterogeneous-dates`;
  - `new-encrypt-command`.
- Ket qua official extra subset:
  - resolved `0/7`;
  - unresolved `7/7`;
  - accuracy `0.0`;
  - artifact runner: `runtime/outputs/terminal_bench_official_harness_20260410T173744Z.json` va `.md`;
  - official result: `runs/jarvis-terminal-core-extra7-20260411t0015z/results.json`.
- Tinh chung 10 task Terminal-Bench Core da duoc lay mau trong phase nay:
  - pass: `hello-world`, `fix-permissions`, `fix-git`;
  - fail: `processing-pipeline`, `csv-to-parquet`, `extract-safely`, `git-workflow-hack`, `modernize-fortran-build`, `heterogeneous-dates`, `new-encrypt-command`;
  - sample success: `3/10`.

### Loi da fix sau khi doc log

- Adapter Terminal-Bench khong con gui raw multiline command vao tmux:
  - truoc fix, heredoc bi sentinel `tmux wait -S done` chen vao delimiter cuoi, lam hong command;
  - sau fix, command nhieu dong duoc encode base64, ghi thanh script tam tai `/tmp/jarvis_terminal_bench_command.sh`, roi chay bang `bash`.
- Prompt adapter da nhac model dung `python3` thay vi `python` khi chua co bang chung `python` ton tai trong container.
- Parser command da co fallback doc JSON-like `command` khi model tra JSON gan dung nhung du noise/trailing brace.
- Regression targeted moi nhat:
  - `python -m pytest tests\test_benchmark_adapters.py -q -p no:cacheprovider`;
  - ket qua: `18 passed`, `1 warning`.
- Full regression moi nhat:
  - `python -m pytest -q -p no:cacheprovider`;
  - ket qua: `241 passed`, `3 warnings`, `7 subtests passed`.

### Rerun sau fix adapter

- Da rerun 3 task bi anh huong boi multiline/heredoc:
  - `csv-to-parquet`;
  - `modernize-fortran-build`;
  - `processing-pipeline`.
- Ket qua post-fix:
  - resolved `0/3`;
  - unresolved `3/3`;
  - accuracy `0.0`;
  - artifact runner: `runtime/outputs/terminal_bench_official_harness_20260410T175037Z.json` va `.md`;
  - official result: `runs/jarvis-terminal-multiline-fix-20260411t0045z/results.json`.
- Ket luan: loi sentinel/multiline da duoc loai bo, nhung 3 task van fail vi nang luc tac vu:
  - `csv-to-parquet`: container khong co `pandas`/`pip`, model chua tim cach tao Parquet bang dependency san co hoac workaround hop le;
  - `modernize-fortran-build`: da sua va build trong `src`, nhung tao `/app/Makefile` sai target/quote, chua dat executable dung theo parser;
  - `processing-pipeline`: da chmod va sua mot so path, nhung chua sua het CRLF/read permission va pipeline van fail o `process_data.sh`.

### Diem yeu con lai can fix tiep

- Terminal agent can cai thien vong lap doc loi sau command: khong nen lap lai `ls`/`cat` qua nhieu buoc khi terminal state da co thong tin.
- Can co strategy offline dependency: khi container khong co `pip`/network/package, model phai inspect tool san co truoc khi chon cach lam.
- Can co checklist tac vu cho shell repair: permission, shebang, CRLF, path tuong doi/tuyet doi, artifact target, va rerun verify.
- Can co guard format: model doi luc tra prose xen command; adapter da recover them, nhung prompt/runner nen do `command_parse_error_rate` rieng.
- SWE-bench official van blocked vi thieu Linux user distro/runner; day la blocker moi truong, khong the co official resolved rate tren native Windows hien tai.

## Cap Nhat Observability Terminal-Bench 2026-04-11 01:02 ICT

- Da them `agent_log_summary` vao `lab/benchmarks/run_terminal_bench_official.py` cho cac run co `--run-id`.
- Metric runner moi gom:
  - `log_files`;
  - `total_steps`;
  - `commands_extracted`;
  - `empty_command_steps`;
  - `command_parse_errors`;
  - `command_parse_error_rate`;
  - `repeated_command_steps`;
  - `repeated_command_rate`;
  - `turn_errors`;
  - `models`;
  - `self_query_types`;
  - summary theo tung task.
- Report `.md` cua Terminal-Bench official runner hien co them block `Agent Log Summary`.
- Doc lai log hien co bang helper moi:
  - subset pass 3 task: `10` steps, `8` commands, parse error rate `0.0`, repeated command rate `0.0`;
  - extra 7 task: `44` steps, `43` commands, parse error rate `0.0`, repeated command rate `0.2093`;
  - multiline-fix rerun 3 task: `23` steps, `22` commands, parse error rate `0.0435`, repeated command rate `0.0` tren historical log truoc JSON-like fallback.
- Prompt `JarvisTerminalBenchAgent` da them discipline rules cho:
  - inspect tool/files truoc khi retry install;
  - checklist shell repair: shebang, executable bit, CRLF, path, permission, expected artifact;
  - tranh lap lai inspection command khi terminal state khong doi;
  - chay verify command truoc khi `DONE`.
- Regression targeted moi nhat:
  - `python -m pytest tests\test_benchmark_adapters.py -q -p no:cacheprovider`;
  - ket qua: `19 passed`, `1 warning`.
- Full regression moi nhat:
  - `python -m pytest -q -p no:cacheprovider`;
  - ket qua: `242 passed`, `3 warnings`, `7 subtests passed`.
