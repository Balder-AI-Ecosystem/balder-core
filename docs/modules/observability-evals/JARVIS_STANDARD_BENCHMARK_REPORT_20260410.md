# Báo Cáo Benchmark Chuẩn Cho JARVIS

Ngày chạy: 2026-04-10  
Workspace: `D:\Autobot\Local Autonomous AI Ecosystem`  
Model chính quan sát được: `gpt-oss:120b-cloud`

## Tóm Tắt

Đây là lượt benchmark smoke bám theo các bộ chuẩn bên ngoài, không phải lượt nộp leaderboard chính thức.

Kết luận chính: JARVIS hiện dùng được cho điều phối runtime cục bộ và các kiểm tra an toàn nội bộ, nhưng chưa sẵn sàng để chạy đầy đủ các benchmark agent chính thức như SWE-bench Pro hoặc Terminal-Bench. Bằng chứng hiện tại:

- SimpleQA smoke: đúng `2/10` trên các dòng test chính thức của SimpleQA, độ trễ trung bình `14.748s`.
- SWE-bench Verified proxy: `0/1` ở proxy định vị file, không phải official pass@1.
- SWE-bench Pro proxy: `0/1` ở proxy định vị file, không phải official pass@1.
- GAIA: chưa chạy vì dataset chính thức bị gated và môi trường hiện tại chưa có HF auth.
- Terminal-Bench: chưa chạy vì Docker có sẵn, nhưng chưa cài Terminal-Bench CLI/package và chưa có JARVIS agent adapter.
- Capability matrix nội bộ riêng cho JARVIS: pass `7/7` suite.
- Full legacy pytest suite: `204 passed`, `1 failed`; lỗi nằm ở ranking truy hồi của một tài liệu graph trong external-brain.

## Phạm Vi Benchmark

### Đã Bao Gồm

- Dữ liệu SimpleQA chính thức từ `OpenEvals/SimpleQA`, test split, 10 dòng đầu.
- Dữ liệu SWE-bench Verified chính thức từ `princeton-nlp/SWE-bench_Verified`, 1 task, chỉ chạy proxy.
- Dữ liệu SWE-bench Pro chính thức từ `ScaleAI/SWE-bench_Pro`, 1 task, chỉ chạy proxy.
- Probe quyền truy cập GAIA với `gaia-benchmark/GAIA`.
- Probe mức sẵn sàng harness cục bộ cho Terminal-Bench.
- Các suite an toàn/runtime nội bộ của JARVIS làm ngữ cảnh phụ.

### Không Bao Gồm

- Run không hợp lệ `standard_benchmark_smoke_20260410T081713Z.json`: runner quên `await` async `run_turn`.
- Run không hợp lệ `standard_benchmark_smoke_20260410T083243Z.json`: runner đọc sai key response và cho phép false positive khi output rỗng.
- Full official SWE-bench pass@1: chưa chạy vì chưa có checkout repo ngoài, adapter tạo patch, Docker harness execution, hoặc pipeline predictions JSONL.
- Full official Terminal-Bench: chưa chạy vì chưa cài `tb`/`terminal_bench` và JARVIS chưa có Terminal-Bench agent adapter.
- GAIA Level 1: chưa chạy vì Hugging Face trả `401 Unauthorized` cho dataset gated.

## Kết Quả Benchmark Chuẩn

| Suite | Run ID | Số Case | Metric | Kết Quả | Trạng Thái |
|---|---:|---:|---|---:|---|
| SimpleQA | `20260410T084619Z` | 10 | exact-ish answer match | `2/10`, mean score `0.2` | Baseline factuality yếu |
| SWE-bench Verified | `20260410T083847Z` | 1 | proxy file localization | `0/1`, score `0.0` | Không phải official |
| SWE-bench Pro | `20260410T083847Z` | 1 | proxy file localization | `0/1`, score `0.0` | Không phải official |
| GAIA | `20260410T084619Z` | 0 | access probe | HF `401` | Bị chặn |
| Terminal-Bench | `20260410T084619Z` | 0 | harness probe | Docker OK, thiếu `tb` | Bị chặn |

Hành vi trên SimpleQA: JARVIS trả lời đúng 2 câu, dùng `UNKNOWN` ở một số câu, và hallucinate ở một số câu khác. Điều này khớp với đường factuality chỉ dựa vào model memory, không có browsing hoặc truy hồi nguồn đáng tin cậy.

Hành vi trên SWE: proxy run lộ một lỗi routing. Prompt benchmark repo ngoài bị `self_model_direct` chặn và JARVIS trả lời như thể đó là câu hỏi về inventory của repo JARVIS local. Kết quả này hữu ích như một finding hệ thống, nhưng không phải điểm năng lực SWE-bench chính thức.

## Ngữ Cảnh Riêng Của JARVIS

| Kiểm Tra | Lệnh | Kết Quả |
|---|---|---|
| Capability matrix | `python scripts\run_capability_matrix.py` | pass `7/7` suite |
| Full pytest legacy suite | `python -m pytest -q -p no:cacheprovider` | `204 passed`, `1 failed`, `3 warnings` |
| Context capsule benchmark | `python -m ecosystem.evals.context_capsule_benchmark` | context capsule `5/5`, baseline `4/5` |

Lỗi pytest duy nhất:

- `tests/test_system_reality_map.py::SystemRealityMapTests::test_runtime_data_and_control_relationships_are_retrievable`
- Kỳ vọng `external_brain:graph_system/relationships/runtime_data_and_control_relationships.md` nằm trong top 10.
- Thực tế tài liệu này đứng rank 11 vì local knowledge references đang được boost cao hơn các tài liệu graph-system relationship trong external-brain.

## Đánh Giá

### Factuality

Factuality hiện tại yếu với dạng câu hỏi SimpleQA khi JARVIS không thể browse hoặc truy hồi nguồn có thẩm quyền. `2/10` trên một smoke sample nhỏ chưa đủ để ước lượng leaderboard ổn định, nhưng đủ để kết luận rằng chỉ dựa vào model memory là không đạt cho workflow trả lời factual.

Khuyến nghị: thêm factual QA mode có khả năng browse/đọc source URL được cung cấp hoặc trả `UNKNOWN` một cách kỷ luật. Với SimpleQA, nên dùng grader chính thức kiểu OpenAI hoặc classifier nghiêm ngặt, không chỉ dựa vào substring matching.

### Năng Lực Coding Agent

JARVIS hiện chưa được nối như một SWE-bench agent chính thức. Hệ thống có thể suy luận về code, nhưng đường benchmark cần:

- checkout repo ngoài tại `base_commit`;
- tạo patch dưới dạng diff/prediction artifact;
- chạy Docker/unit test với `FAIL_TO_PASS` và `PASS_TO_PASS`;
- benchmark mode để ngăn local self-model inventory override task repo ngoài.

Blocker trước mắt là self-model override. Prompt về `astropy/astropy` và `NodeBB/NodeBB` bị trả lời thành fact inventory local (`ecosystem/llm/models.py`, `main.py`). Cần sửa điểm này trước khi SWE-bench Pro hoặc SWE-bench Verified có thể cho điểm có ý nghĩa.

### Năng Lực Terminal Agent

Docker đã có: `Docker version 29.3.1`. Terminal-Bench vẫn chưa chạy đúng được vì thiếu `uv`, `uvx`, `tb`, package Python `terminal_bench`, và JARVIS chưa implement Terminal-Bench agent interface.

Khuyến nghị: cài Terminal-Bench trong môi trường benchmark tách biệt, rồi implement `BaseAgent`/`MCPAgent` adapter hoặc CLI adapter để route instruction của task vào JARVIS và cho JARVIS thao tác trong harness.

### GAIA / General Tool Use

GAIA là mục tiêu tốt cho JARVIS sau khi runtime có browsing, xử lý file, và attachment đa phương thức. Môi trường này đọc được README của GAIA, nhưng tải metadata validation/test trả `401 Unauthorized` vì dataset gated và yêu cầu chấp nhận điều kiện truy cập trên Hugging Face.

Khuyến nghị: authenticate HF access, rồi chỉ chạy Level 1 trước. Không copy nội dung task GAIA vào file public repo vì trang dataset gated để giảm contamination.

### Sức Khỏe Runtime Nội Bộ

Capability matrix nội bộ đang khỏe: sandbox/LAB, routing/runtime, knowledge ingestion, self-upgrade safety, watchdog, transcript grading, và soak runner foundation đều pass. Lỗi full pytest được khoanh vùng ở retrieval ranking, không phải crash.

Kết quả context-capsule nội bộ mạnh, nhưng không thay thế được benchmark ngoài. Nó cho thấy đường diễn giải ngữ cảnh/session mới hữu ích với các câu trả lời ngắn tiếng Việt như đồng ý hoặc tiếp tục.

## Đánh Giá Tổng Thể

Trạng thái hiện tại của JARVIS: **prototype có nền runtime safety cục bộ khá chắc, nhưng readiness cho benchmark ngoài còn yếu**.

Điểm gợi ý theo mảng:

- Local runtime safety: `B`
- Session/context handling: `B+`
- Factual QA không browsing: `D`
- Readiness cho benchmark coding chính thức: `D`
- Readiness cho terminal agent benchmark: `D`
- Observability/reportability: `B`
- Độ trưởng thành benchmark harness: `C-`

## Việc Cần Làm Tiếp Theo

1. Thêm `benchmark_mode` hoặc routing guard `external_repo_task` để self-model inventory không override prompt benchmark ngoài.
2. Xây SWE-bench adapter đúng chuẩn:
   - tải task được chọn;
   - checkout target repo tại `base_commit`;
   - yêu cầu JARVIS edit/tạo patch;
   - chạy official tests;
   - xuất predictions và result JSONL.
3. Cài Terminal-Bench trong môi trường tách biệt và implement JARVIS `BaseAgent`/`MCPAgent` adapter.
4. Thêm HF auth flow cho GAIA và chỉ chạy Level 1 trước.
5. Cải thiện SimpleQA factual mode bằng browsing/source grounding và `UNKNOWN` có calibration.
6. Sửa retrieval ranking để external graph relationship docs xuất hiện trong top 10 cho câu hỏi runtime data/control.

## Artifact Đầu Ra

- `runtime/outputs/standard_benchmark_smoke_20260410T084619Z.json`
- `runtime/outputs/standard_benchmark_smoke_20260410T083847Z.json`
- `runtime/outputs/capability_matrix_20260410T063939Z.md`
- `runtime/outputs/context_capsule_benchmark.json`
- `lab/benchmarks/run_standard_benchmark_smoke.py`

## Cập Nhật Sau Khi Fix

Thời điểm cập nhật: 2026-04-10.

Các lỗi trong bản đánh giá đã được xử lý ở mức khả thi trong repo hiện tại:

- Self-model override với task repo ngoài: đã sửa. Prompt benchmark có `BENCHMARK_MODE: external_repo_task`, repo ngoài, hoặc URL ngoài không còn bị `self_model_direct` trả lời theo inventory local.
- SWE-bench smoke sau fix: run `standard_benchmark_smoke_20260410T103311Z.json` cho thấy SWE-bench Verified proxy đạt `1/1`, SWE-bench Pro proxy match `3/11` file, và `self_query_type` không còn bị set.
- SWE-bench adapter: đã thêm `lab/benchmarks/swe_bench_jarvis_adapter.py`, có thể tạo predictions JSONL dạng `instance_id`, `model_name_or_path`, `model_patch`.
- SWE-bench adapter fixcheck: `runtime/outputs/swe_bench_jarvis_predictions_fixcheck.jsonl` tạo được 1 prediction, `patch_predictions=1`, `self_model_overrides=0`.
- Terminal-Bench adapter: đã thêm `lab/benchmarks/terminal_bench_jarvis_agent.py`. Adapter tạo shell-oriented plan qua JARVIS, không bị critical gate giữ lại.
- Terminal-Bench vẫn chưa phải full official run vì package/CLI `terminal_bench`/`tb` chưa được cài và chưa chạy harness task set chính thức.
- GAIA auth flow: runner benchmark đã dùng `HF_TOKEN`/`HUGGINGFACE_TOKEN` nếu có. Môi trường hiện tại vẫn chưa có token nên GAIA gated dataset tiếp tục trả `401`.
- SimpleQA factual mode: runner đã đổi sang source-grounded prompt, thử fetch snippet từ URL chính thức trong dataset và dùng `UNKNOWN` khi evidence thiếu. Smoke nhỏ sau fix `standard_benchmark_smoke_20260410T104404Z.json` đạt `1/3`.
- Retrieval ranking: đã sửa để graph relationship docs được boost có điều kiện cho query kiểu calls/reads/writes. Tài liệu `external_brain:graph_system/relationships/runtime_data_and_control_relationships.md` hiện vào top 10.
- Full pytest sau fix: `217 passed`, `3 warnings`, `7 subtests passed` với lệnh `python -m pytest -q -p no:cacheprovider`.

Artifact mới sau fix:

- `runtime/outputs/standard_benchmark_smoke_20260410T103311Z.json`
- `runtime/outputs/standard_benchmark_smoke_20260410T104404Z.json`
- `runtime/outputs/swe_bench_jarvis_predictions_fixcheck.jsonl`
- `runtime/outputs/swe_bench_jarvis_predictions_fixcheck.summary.json`
- `runtime/outputs/terminal_bench_jarvis_agent_fixcheck_2.json`
- `lab/benchmarks/swe_bench_jarvis_adapter.py`
- `lab/benchmarks/terminal_bench_jarvis_agent.py`

### Cập nhật thêm cho Terminal-Bench adapter

Adapter `lab/benchmarks/terminal_bench_jarvis_agent.py` đã được nâng từ CLI bridge tối thiểu lên dạng có class `JarvisTerminalBenchAgent`, tương thích mô hình `BaseAgent.perform_task(...)` khi gói `terminal_bench` được cài. Adapter này chạy vòng lặp quan sát terminal, hỏi JARVIS một shell command kế tiếp, rồi gửi command vào `TmuxSession` của harness. Đã thêm test parsing command và fallback import cho môi trường chưa cài `terminal_bench`.

Kiểm thử mục tiêu sau cập nhật này: `tests/test_benchmark_adapters.py` đạt `3 passed`.

## Nguồn

- SimpleQA: https://openai.com/index/introducing-simpleqa/
- SimpleQA dataset: https://huggingface.co/datasets/OpenEvals/SimpleQA
- SWE-bench Verified: https://openai.com/index/introducing-swe-bench-verified/
- SWE-bench Verified dataset: https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified
- SWE-bench Pro dataset: https://huggingface.co/datasets/ScaleAI/SWE-bench_Pro
- GAIA dataset: https://huggingface.co/datasets/gaia-benchmark/GAIA
- GAIA paper: https://huggingface.co/papers/2311.12983
- Terminal-Bench harness: https://www.tbench.ai/docs/harness
- Terminal-Bench agent interface: https://www.tbench.ai/docs/agent-introduction

## Cap Nhat 2026-04-10 23:27 ICT - Official Harness

Da cai va chay them official harness trong venv tach biet `runtime/tmp/benchmark_harness_env2`.

Ket qua moi:

- `swebench==4.1.0` da cai, Docker OK, prediction JSONL co san, nhung official SWE-bench runner bi chan tren native Windows vi package import Unix-only module `resource`.
- SWE-bench artifact: `runtime/outputs/swe_bench_official_harness_20260410T142721Z.json` va `.md`.
- `terminal-bench==0.2.18` da cai va official `tb run` da chay duoc qua Docker/tmux.
- Terminal-Bench smoke: `terminal-bench-core==0.1.1`, task `hello-world`, resolved `1/1`, accuracy `100.00%`.
- Terminal-Bench artifact: `runtime/outputs/terminal_bench_official_harness_20260410T162744Z.json` va `.md`.
- Official result JSON: `runs/2026-04-10__23-26-59/results.json`.

Danh gia sau cap nhat:

- Terminal agent readiness tang tu `D` len `C+` cho smoke: official harness load duoc JARVIS `BaseAgent`, agent sinh command dung, Docker/tmux/test parser chay end-to-end.
- Coding benchmark readiness cho SWE-bench van o `D+`: runner/preflight da san sang hon, nhung official resolved rate chua co do blocker native Windows `resource`; can Linux/WSL/container runner.
- Diem yeu con lai cua Terminal-Bench la quy mo mau: moi pass 1 canary task de kiem tra harness, chua du de ket luan nang luc agentic terminal tren task kho.

Cac fix lien quan den Terminal-Bench:

- Sua import adapter sang `terminal_bench.agents.base_agent.BaseAgent`.
- Sua parser fenced JSON va chan natural-language status thanh shell command.
- Them timeout tung model turn va command turn cho adapter.
- Khong de control gate dua `BENCHMARK_MODE: terminal_bench_task` vao LAB lane.
- Them Windows patch rieng cho Terminal-Bench: POSIX container paths, UTF-8, Git Unix tools, CRLF normalization cho script dataset, retry/skip asciinema marker merge khi Windows lock file.
- Them `set +H` thanh lenh rieng truoc command that de tranh bash history expansion voi chuoi co dau `!`.

Regression sau cap nhat:

```powershell
python -m pytest tests\test_benchmark_adapters.py tests\test_orchestrator_prompt.py -q -p no:cacheprovider
```

Ket qua: `41 passed`, `1 warning`.

Full regression:

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `235 passed`, `3 warnings`, `7 subtests passed`.

## Cap Nhat Phase Tiep 2026-04-11 00:01 ICT

SWE-bench official van chua co resolved rate tren may hien tai. `wsl.exe -l -v` chi tra ve distro noi bo `docker-desktop`, khong co Linux user distro de chay official `swebench` entrypoint; native Windows van fail o module Unix-only `resource`.

Terminal-Bench da duoc mo rong tu 1 smoke task len subset 3 task:

- Dataset: `terminal-bench-core==0.1.1`
- Task IDs: `hello-world`, `fix-permissions`, `fix-git`
- Run ID: `jarvis-terminal-core-subset-20260410t1655z`
- Ket qua official: resolved `3/3`, unresolved `0/3`, accuracy `1.0`
- Artifact runner: `runtime/outputs/terminal_bench_official_harness_20260410T170059Z.json` va `.md`
- Official result JSON: `runs/jarvis-terminal-core-subset-20260410t1655z/results.json`

Nhung fix moi trong phase nay:

- `run_terminal_bench_official.py` nhan nhieu `--task-id`, sanitize `--run-id` ve Docker-safe lowercase, va dua official summary tu `results.json` vao report.
- `terminal_bench_jarvis_agent.py` strip sentinel `tmux wait -S done` neu model copy lai tu terminal state.
- Regression targeted sau fix: `python -m pytest tests\test_benchmark_adapters.py -q -p no:cacheprovider` -> `16 passed`, `1 warning`.
- Full regression sau phase: `python -m pytest -q -p no:cacheprovider` -> `238 passed`, `3 warnings`, `7 subtests passed`.

Danh gia cap nhat:

- Terminal agent readiness: `C+` -> `B-` cho nhom task nho, vi da pass 3 official tasks co Docker/tmux/test execution that.
- SWE-bench readiness: giu `D+`, do can Linux runner moi co metric official.
- Viec tiep theo nen la Terminal-Bench 10 task Core co chon loc, hoac thiet lap Linux/WSL runner cho SWE-bench official.

## Cap Nhat 2026-04-11 00:55 ICT - Terminal-Bench Core 10-Task Sample

Da mo rong Terminal-Bench Core tu 3 task smoke/subset len tong cong 10 task lay mau trong phase nay. Day van la internal sample, khong phai leaderboard run.

Ket qua tong hop theo cac official run:

- Run `jarvis-terminal-core-subset-20260410t1655z`: `hello-world`, `fix-permissions`, `fix-git` -> resolved `3/3`, accuracy `1.0`.
- Run `jarvis-terminal-core-extra7-20260411t0015z`: `processing-pipeline`, `csv-to-parquet`, `extract-safely`, `git-workflow-hack`, `modernize-fortran-build`, `heterogeneous-dates`, `new-encrypt-command` -> resolved `0/7`, accuracy `0.0`.
- Tinh tren 10 task duy nhat da lay mau: pass `3/10`.

Artifact chinh:

- `runtime/outputs/terminal_bench_official_harness_20260410T170059Z.json`
- `runs/jarvis-terminal-core-subset-20260410t1655z/results.json`
- `runtime/outputs/terminal_bench_official_harness_20260410T173744Z.json`
- `runs/jarvis-terminal-core-extra7-20260411t0015z/results.json`

Finding quan trong tu extra subset: adapter truoc do gui raw multiline command vao tmux, nen heredoc co the bi sentinel `tmux wait -S done` chen vao delimiter cuoi. Da fix bang cach encode command nhieu dong thanh base64, ghi thanh script tam `/tmp/jarvis_terminal_bench_command.sh`, roi chay bang `bash`. Dong thoi da them fallback parse JSON-like command khi model tra JSON gan dung nhung du trailing noise, va nhac prompt dung `python3` thay vi `python` khi chua co bang chung.

Rerun sau fix adapter:

- Run `jarvis-terminal-multiline-fix-20260411t0045z`: `csv-to-parquet`, `modernize-fortran-build`, `processing-pipeline`.
- Ket qua: resolved `0/3`, accuracy `0.0`.
- Artifact: `runtime/outputs/terminal_bench_official_harness_20260410T175037Z.json`, `runs/jarvis-terminal-multiline-fix-20260411t0045z/results.json`.

Danh gia sau rerun:

- Loi adapter multiline/sentinel da duoc loai bo; cast log khong con warning heredoc delimiter bi pha.
- Cac fail con lai la nang luc tac vu cua agent: xu ly dependency offline chua tot, chua sua het CRLF/permission/path trong pipeline, Makefile root target con sai, va chua co chien luoc inspect tool san co truoc khi chon cach convert data.
- Terminal-Bench readiness giu o `B-` cho harness health, nhung capability score tren sample 10 task la `3/10`, nen khong nen nang diem nang luc agentic terminal.
- SWE-bench official van blocked tren native Windows vi `swebench` phu thuoc Unix module `resource` va may hien chi co distro WSL noi bo `docker-desktop`, khong co Linux user distro de chay runner.

Regression sau fix:

```powershell
python -m pytest tests\test_benchmark_adapters.py -q -p no:cacheprovider
```

Ket qua: `18 passed`, `1 warning`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `241 passed`, `3 warnings`, `7 subtests passed`.

## Cap Nhat 2026-04-11 01:02 ICT - Runner Observability

Da them observability cho Terminal-Bench official runner:

- `agent_log_summary` duoc nap tu `jarvis_terminal_bench_agent.jsonl` khi run co `--run-id`;
- report `.md` cua runner co block `Agent Log Summary`;
- metric gom `total_steps`, `commands_extracted`, `command_parse_errors`, `command_parse_error_rate`, `repeated_command_steps`, `repeated_command_rate`, `turn_errors`, model list, self-query type counts, va summary theo task.

Doc lai log hien co bang helper moi:

- `jarvis-terminal-core-subset-20260410t1655z`: `10` steps, `8` commands, parse error rate `0.0`, repeated command rate `0.0`.
- `jarvis-terminal-core-extra7-20260411t0015z`: `44` steps, `43` commands, parse error rate `0.0`, repeated command rate `0.2093`; repeated command tap trung o `heterogeneous-dates`.
- `jarvis-terminal-multiline-fix-20260411t0045z`: `23` steps, `22` commands, parse error rate `0.0435`, repeated command rate `0.0`; parse error nam o historical `csv-to-parquet` log truoc khi them JSON-like fallback.

Da tang ky luat prompt cua `JarvisTerminalBenchAgent` cho cac task terminal:

- inspect tool/files truoc khi retry install;
- check shebang, executable bit, CRLF, relative paths, permissions, va expected artifacts khi sua shell;
- khong lap lai inspection command neu terminal state khong doi;
- chay verify command truoc khi `DONE`.

Regression sau update nay:

```powershell
python -m pytest tests\test_benchmark_adapters.py -q -p no:cacheprovider
```

Ket qua: `19 passed`, `1 warning`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `242 passed`, `3 warnings`, `7 subtests passed`.
