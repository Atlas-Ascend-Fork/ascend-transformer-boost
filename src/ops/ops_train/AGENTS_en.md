# AGENTS.md — Training Operator Module

> **Location**: `src/ops/ops_train/` | **Operator count**: 10 | **Generated**: 2026-07-03

---

## 1. Module Overview


| Category             | Count | Operators                                                                                                              |
| -------------------- | ---- | ---------------------------------------------------------------------------------------------------------------------- |
| Forward              | 4    | fast_soft_max, gen_attention_mask, laser_attention, strided_batch_matmul                                               |
| Backward/Grad        | 6    | fast_soft_max_grad, laser_attention_grad, rms_norm_backward, rope_grad, pad_with_hidden_state, unpad_with_hidden_state |

---

## 2. Standard File Organization

```
src/ops/ops_train/{op_name}/
  ├── {op_name}_operation.h        ← Operation class declaration
  ├── {op_name}_operation.cpp      ← Parameter validation + Runner dispatch
  ├── {op_name}_ops_runner.h       ← Native Ops wrapper
  └── {op_name}_ops_runner.cpp     ← Native Ops Tiling + Kernel launch
```

**Difference from inference Ops**: there is no ACLNN Runner; a uniform 4-file structure is used, and the parameter header file is `include/atb/train_op_params.h`.

---

## 3. Complete Op List


| Op                                                  | Category | Description              |
| --------------------------------------------------- | ---- | ------------------------ |
| [fast_soft_max](fast_soft_max/)                     | Forward | Fast Softmax training forward    |
| [gen_attention_mask](gen_attention_mask/)           | Forward | Generates the attention mask      |
| [laser_attention](laser_attention/)                 | Forward | Laser Attention training forward |
| [strided_batch_matmul](strided_batch_matmul/)       | Forward | Strided Batch MatMul     |
| [fast_soft_max_grad](fast_soft_max_grad/)           | Backward | Fast Softmax backward        |
| [laser_attention_grad](laser_attention_grad/)       | Backward | Laser Attention backward     |
| [rms_norm_backward](rms_norm_backward/)             | Backward | RMS Norm backward            |
| [rope_grad](rope_grad/)                             | Backward | RoPE backward                |
| [pad_with_hidden_state](pad_with_hidden_state/)     | Mixed | Padding + Hidden State   |
| [unpad_with_hidden_state](unpad_with_hidden_state/) | Mixed | Unpadding + Hidden State |

---

## 4. Agent Workflow

```
1. Read include/atb/train_op_params.h  — Check the parameter structs
2. Read {op}_operation.cpp             — Understand parameter validation
3. Read {op}_ops_runner.cpp            — Understand kernel calls
4. Read .agent/knowledge/routing/{op}.md — Routing guidance (if generated)
```

---

## 5. Related Modules

- [Inference operators](../ops_infer/AGENTS_en.md)
- [Kernel module](../../kernels/kernels/AGENTS_en.md)
- [Knowledge base main index](../../../.agent/knowledge/README.md)
