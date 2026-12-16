# AGENTS.md — Inference Operator Module

> **Location**: `src/ops/ops_infer/` | **Operator count**: 71 | **Generated**: 2026-07-03
>
> When an AI agent encounters this module for the first time, reading this document is enough to understand the full picture. For detailed knowledge entries, see `.agent/knowledge/`.

---

## 1. Module Overview

`ops_infer/` contains all **inference** ATB operators, grouped into 6 categories by function:

| Category | Count | Typical Operators |
|------|------|---------|
| Norm (normalization) | 5 | layer_norm, rms_norm, cohere_layernorm |
| Attention | 10 | self_attention, paged_attention, multi_latent_attention |
| Activation (activation/quantization) | 7 | activation, elewise, swiglu_quant, rope, softmax |
| Communication | 11 | all_gather, all_reduce, all_to_all, broadcast |
| Linear (linear layers) | 3 | linear, linear_parallel, linear_sparse |
| Other | 35 | slice, concat, gather, transpose, sort, fill |

---

## 2. Standard File Organization

```
src/ops/ops_infer/{op_name}/
  ├── {op_name}_operation.h        ← Operation class declaration
  ├── {op_name}_operation.cpp      ← Parameter validation + Runner dispatch
  ├── {op_name}_aclnn_runner.h     ← ACLNN wrapper (if any)
  ├── {op_name}_aclnn_runner.cpp   ← ACLNN implementation
  ├── {op_name}_ops_runner.h       ← Native Ops wrapper
  └── {op_name}_ops_runner.cpp     ← Native Ops implementation
```

Parameter definitions: `include/atb/infer_op_params.h`

---

## 3. Agent Workflow

### Understanding an Op (Recommended Path)

```
1. Read .agent/knowledge/routing/{op_name}.md     — File list + reading order (30s)
2. Read the ops_infer/{op_name}/ source code as needed — Follow the routing order
3. Read .agent/knowledge/ops/{cat}/{op}/index.md   — Complete knowledge entry (if generated)
```

### Common Tasks

| Task | Path | Time |
|------|------|------|
| Look up parameter definitions | `include/atb/infer_op_params.h` | 30s |
| Look up a kernel | `../kernels/kernels/{subpath}/` | 1min |
| Look up Op routing | `.agent/knowledge/routing/{op_name}.md` | 30s |
| Look up a knowledge entry | `.agent/knowledge/ops/{cat}/{op}/index.md` | 1min |
| Look up the full Op list | `.agent/knowledge/README.md` | 30s |

---

## 4. Full Op Index

### XL — Compound/Extra-large (1)
[self_attention](self_attention/) — 27 files, BMM1→Softmax→BMM2 Pipeline

### L — Large (8)
[elewise](elewise/), [linear](linear/), [linear_parallel](linear_parallel/), [mla_preprocess](mla_preprocess/), [paged_attention](paged_attention/), [reshape_and_cache](reshape_and_cache/), [ring_mla](ring_mla/), [rms_norm](rms_norm/)

### M — Medium (24)
[activation](activation/), [as_strided](as_strided/), [concat](concat/), [cumsum](cumsum/), [fill](fill/), [fused_add_topk_div](fused_add_topk_div/), [gather](gather/), [gather_pre_rms_norm](gather_pre_rms_norm/), [gmm_deq_swiglu_quant_gmm_deq](gmm_deq_swiglu_quant_gmm_deq/), [grouped_matmul_with_routing](grouped_matmul_with_routing/), [layer_norm](layer_norm/), [mm_deq_swiglu_quant_mm_deq](mm_deq_swiglu_quant_mm_deq/), [multi_latent_attention](multi_latent_attention/), [paged_cache_load](paged_cache_load/), [reduce](reduce/), [repeat](repeat/), [rope](rope/), [slice](slice/), [softmax](softmax/), [sort](sort/), [split](split/), [swiglu_quant](swiglu_quant/), [transdata](transdata/), [transpose](transpose/)

### S — Simple (38)
[all_gather](all_gather/), [all_gatherv](all_gatherv/), [all_reduce](all_reduce/), [all_to_all](all_to_all/), [all_to_allv](all_to_allv/), [all_to_allvv2](all_to_allvv2/), [block_copy](block_copy/), [broadcast](broadcast/), [cohere_layernorm](cohere_layernorm/), [dynamic_ntk](dynamic_ntk/), [faupdate](faupdate/), [gating](gating/), [group_topk](group_topk/), [grouped_matmul_inplace_add](grouped_matmul_inplace_add/), [index_add](index_add/), [kv_cache](kv_cache/), [layer_norm_with_stride](layer_norm_with_stride/), [linear_sparse](linear_sparse/), [multinomial](multinomial/), [nonzero](nonzero/), [norm_rope_reshape](norm_rope_reshape/), [onehot](onehot/), [pad](pad/), [razor_fusion_attention](razor_fusion_attention/), [recv](recv/), [reduce_scatter](reduce_scatter/), [reduce_scatterv](reduce_scatterv/), [relay_attention](relay_attention/), [reshape_and_cache_omni](reshape_and_cache_omni/), [reshape_and_cache_with_stride](reshape_and_cache_with_stride/), [rms_norm_with_stride](rms_norm_with_stride/), [rope_q_concat](rope_q_concat/), [scatter_elements_v2](scatter_elements_v2/), [send](send/), [set_value](set_value/), [topk_topp_sampling](topk_topp_sampling/), [unpad](unpad/), [where](where/)

---

## 5. Related Modules

- [Training operators](../ops_train/AGENTS_en.md)
- [Kernel module](../../kernels/kernels/AGENTS_en.md)
- [Knowledge base main index](../../../.agent/knowledge/README.md)
