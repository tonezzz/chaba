# Hugging Face model research for image work — 2026-11-27

Read-only HF API queries (public, no token) plus AI Hub captures of model/file pages.

## Qwen3-8B GGUF comparison

| Repo | Quantizations captured | Notable sizes |
|---|---|---|
| Qwen/Qwen3-8B-GGUF (official, 866k downloads) | 5 | Q4_K_M 5.03 GB, Q5_K_M 5.85 GB, Q6_K 6.73 GB, Q8_0 8.71 GB |
| bartowski/Qwen_Qwen3-8B-GGUF | 24 | IQ2_M 3.05 GB … Q4_K_M 5.03 GB … bf16 16.4 GB |

Recommendation: official Qwen repo for provenance, `Q4_K_M` (5.03 GB) as the balanced default — also the quantization the llama.cpp page demonstrates. `Q5_K_M` (5.85 GB) is the quality upgrade where memory allows; `Q3_K_M` (4.12 GB) for constrained hosts.

## Image generation / editing

| model | HF downloads / likes | Fit |
|---|---|---|
| Qwen/Qwen-Image-Edit-2511 | 241k / 1,592 | text+image-to-image editing; GGUF via unsloth (1.07M dl) for local batch |
| black-forest-labs/FLUX.1-Kontext-dev | 149k / 2,991 | high-quality instruction-based editing; GGUF ports exist |
| Comfy-Org/Qwen-Image-Edit | 1.95M / 532 | ComfyUI packaging of the same editor |

Existing lane `scripts/adobe-stock/gemini-image-edit.py` uses Gemini Nano Banana (Interactions API) — keep it as the primary, with Qwen-Image-Edit/FLUX Kontext as offline or batch alternatives. Tony remains the QC gate.

## Upscaling / resize

| model | Fit |
|---|---|
| Comfy-Org/Real-ESRGAN | weights for the existing `realesrgan-ncnn` backend |
| SwinIR x4 / x2 (Neurobrix, valhalla ports) | spandrel backend in `upscale-eval.py` (already supports SwinIR/HAT/RRDB/DAT) |
| Real-ESRGAN ONNX / LiteRT | optional deployment formats for lighter hosts |

Use `upscale-eval.py` metrics (laplacian variance, roundtrip PSNR/SSIM, flat-region gain) to compare — no ground truth exists for generated images.

## Masking / inpainting for composites

| model | HF downloads / likes | Fit |
|---|---|---|
| ZhengPeng7/BiRefNet | 963k / 689 | referring segmentation, strong background removal for `inpaint-mask.py` |
| ZhengPeng7/BiRefNet_HR-matting | 43k / 86 | high-resolution matting |
| facebook/sam2.1-hiera-small / tiny | 178k / 158k | interactive masks for `mask-picker.html` / `inpaint-composite.py` |

## Adobe Stock QC support (advisory only)

| model | Fit |
|---|---|
| openai/clip-vit-base-patch32 (16.3M dl) | image similarity / dedupe / campaign coverage checks |
| shunk031/aesthetics-predictor-v2 (11k dl) | advisory aesthetic pre-score; never replaces Tony's QC |

Guardrails: no secrets in dumps; model downloads stay on the GCS/HF lane, not in the repo; QC remains human-gated; compare any local backend against the existing Gemini edit lane before adopting.
