# AGENTS.md — Kernel Module

> **Location**: `src/kernels/kernels/` + `src/kernels/mixkernels/` | **Generated**: 2026-07-03

---

## 1. Module Overview

| Directory | Purpose | Subdirectory Count |
|------|------|---------|
| `src/kernels/kernels/` | Standard kernels — categorized by function | ~35 |
| `src/kernels/mixkernels/` | Fused kernels — multi-operator large kernels | ~5 |

---

## 2. Standard Kernel Directories

| Subdirectory | Covered Op | Description |
|--------|--------|------|
| `norm/` | layer_norm, rms_norm, cohere_layernorm | Normalization |
| `attention/` | attention series | Attention (excluding FA) |
| `activation/` | activation series | Activation functions |
| `elewise/` | elewise | Element-wise operations |
| `softmax/` | softmax | Softmax |
| `matmul/` | linear, strided_batch_matmul | Matrix multiplication |
| `concat/` | concat | Tensor concatenation |
| `split/` | split | Tensor splitting |
| `slice/` | slice | Tensor slicing |
| `gather/` | gather | Tensor gathering |
| `transpose/` | transpose | Tensor transposition |
| `transdata/` | transdata | Data format conversion |
| `reduce/` | reduce | Tensor reduction |
| `sort/` | sort | Sorting |
| `fill/` | fill | Filling |
| `copy/` | block_copy | Copying |
| `cumsum/` | cumsum | Cumulative summation |
| `expand/` | broadcast, repeat | Expansion/Broadcasting |
| `asstrided/` | as_strided | Strided view |
| `nonzero/` | nonzero | Non-zero indices |
| `onehot/` | onehot | One-Hot encoding |
| `multinomial/` | multinomial | Multinomial sampling |
| `index/` | index_add | Index operations |
| `logprobs_sample/` | topk_topp_sampling | Sampling |
| `dynamic_ntk/` | dynamic_ntk | Dynamic NTK |
| `faUpdate/` | faupdate | FA update |
| `group_topk/` | group_topk | Grouped TopK |
| `moe_gate_corr/` | gating | MoE Gate |
| `scatter_elements_v2/` | scatter_elements_v2 | Scatter update |
| `reverse/`, `zeroslike/` | — | Auxiliary operations |

### Standard Kernel File Organization

```
src/kernels/kernels/{subpath}/
  ├── {name}_kernel.h / .cpp      ← Kernel main implementation
  ├── {name}_tiling.h / .cpp      ← Tiling computation
  └── CMakeLists.txt              ← Build configuration
```

---

## 3. Fused Kernels (`mixkernels/`)

| Subdirectory | Covered Op |
|--------|--------|
| `laser_attention/` | self_attention, paged_attention, multi_latent_attention, relay_attention, swiglu_quant, linear, rms_norm |
| `razor_fusion_attention/` | razor_fusion_attention |

Fused kernel features: a single kernel completes multi-stage computation (such as BMM1→Softmax→BMM2), including SoC-specific code.

---

## 4. Agent Workflow

### Analyzing a Kernel

```
1. Search the Op name in the table above → find the kernel subdirectory
2. Read {name}_tiling.h    → Tiling strategy
3. Read {name}_kernel.cpp  → Kernel launch parameters + workspaceSize
4. Read {name}_compute.h   → Computation logic (dtype conversion is here)
```

### Key Concepts

| Term | Meaning | Where to Look |
|------|------|---------|
| **Tiling** | Splitting large tensors into small blocks that fit the UB | `*_tiling.h` |
| **Workspace** | Extra HBM memory requirements | `*_kernel.cpp` → workspaceSize |
| **UB** | On-chip cache of 192KB | Tiling constraint |
| **PrecType** | Kernel template precision parameter | `*_common.h` |

---

## 5. Related Modules

- [Inference operators](../../ops/ops_infer/AGENTS_en.md)
- [Training operators](../../ops/ops_train/AGENTS_en.md)
- [Knowledge base main index](../../../.agent/knowledge/README.md)
