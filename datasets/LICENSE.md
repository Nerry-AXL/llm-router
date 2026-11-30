# Dataset Licenses

This evaluation uses prompts from public benchmarks and synthetic data.
All data is used for research and evaluation purposes only.

## Public Benchmarks

### GSM8K (Math)
- **Source:** OpenAI GSM8K Dataset
- **URL:** https://huggingface.co/datasets/openai/gsm8k
- **License:** MIT
- **Usage:** 100 sampled prompts from test set
- **Citation:** Cobbe et al., 2021

### MBPP (Code)
- **Source:** Google MBPP Dataset
- **URL:** https://huggingface.co/datasets/google-research-datasets/mbpp
- **License:** CC-BY-4.0
- **Usage:** 100 sampled prompts from test set
- **Citation:** Austin et al., 2021

### ARC-Challenge (Reasoning)
- **Source:** AI2 ARC Dataset
- **URL:** https://huggingface.co/datasets/allenai/ai2_arc
- **License:** CC-BY-SA-4.0
- **Usage:** 100 sampled prompts from challenge set
- **Citation:** Clark et al., 2018

## Synthetic Data

### Chat Prompts
- **Source:** Generated for this project
- **License:** CC0-1.0 (Public Domain)
- **Usage:** 100 prompts covering various topics
- **Method:** Template-based generation with diverse topics

## Compliance

✓ All datasets allow research use
✓ All datasets allow redistribution of samples
✓ All licenses are compatible with this project
✓ No personally identifiable information (PII)
✓ No proprietary or confidential data

## Random Seed

Sampling uses `random.seed(42)` for reproducibility.
