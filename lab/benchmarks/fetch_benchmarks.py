import os
try:
    from huggingface_hub import hf_hub_download
except ImportError:
    print("[ERROR] huggingface_hub is not installed. Run 'pip install huggingface_hub' first.")
    exit(1)

# Configuration
SAVE_DIR = "runtime/data/external_brain/evaluation/benchmarks/raw"
os.makedirs(SAVE_DIR, exist_ok=True)

BENCHMARKS = [
    {"repo": "openai/gsm8k", "filename": "main/test.jsonl", "label": "GSM8K (Math)"},
    {"repo": "openai/humaneval", "filename": "data/HumanEval.jsonl.gz", "label": "HumanEval (Code)"},
    {"repo": "google-research/mbpp", "filename": "mbpp.jsonl", "label": "MBPP (Python)"},
    {"repo": "cais/mmlu", "filename": "all_languages.csv", "label": "MMLU (Logic/Knowledge)"}
]

def download_all():
    print(f"[START] Re-acquiring {len(BENCHMARKS)} standard benchmarks...")
    for bm in BENCHMARKS:
        try:
            print(f"[FETCHING] {bm['label']} from {bm['repo']}...")
            path = hf_hub_download(
                repo_id=bm['repo'],
                filename=bm['filename'],
                repo_type="dataset",
                local_dir=os.path.join(SAVE_DIR, bm['label'].split()[0])
            )
            print(f"[SUCCESS] {bm['label']} saved to: {path}")
        except Exception as e:
            print(f"[FAILED] {bm['label']} download error: {e}")

if __name__ == "__main__":
    download_all()
    print("[DONE] Benchmark Re-acquisition complete.")
