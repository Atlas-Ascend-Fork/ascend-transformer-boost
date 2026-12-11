# 测试框架指南

## 概述

ATB测试框架是一套数据驱动的算子测试系统，支持通过CSV文件声明式定义测试用例，自动完成张量生成、算子执行、golden对比和精度/性能验证。框架分为两层：

- **Python层**（`CsvOpsTestTool`）：CSV驱动的测试入口，负责用例解析、数据生成、结果验证
- **C++层**（`atb_torch`）：PyTorch自定义类，桥接ATB算子与PyTorch张量，供Python层调用

除 CSV 数据驱动测试外，ATB 仓库还提供基于 gtest 的 C++ 单元测试（`atb_unittest`、`kernels_unittest` 等），其构建与运行方式参见下文「运行 C++ 单元测试」章节。

## 环境依赖

### 编译依赖

以下依赖在编译测试框架（`bash scripts/build.sh testframework`）时必须存在，提供头文件和链接库：

| 依赖 | 用途 | 验证命令 |
|------|------|---------|
| CANN toolkit | ATB编译基础 | `echo $ASCEND_HOME_PATH` |
| PyTorch | C++层编译链接`torch/script.h`等头文件及`libtorch.so` | `python3 -c "import torch; print(torch.__file__)"` |
| TorchNPU | C++层编译链接`torch_npu`头文件及`libtorch_npu.so` | `pip show torch-npu` |

PyTorch及TorchNPU的安装请参考[华为昇腾PyTorch安装指南](https://www.hiascend.com/document/detail/zh/Pytorch/2600/configandinstg/instg/docs/zh/installation_guide/installation_description.md)。

### 运行依赖

运行CSV测试时需要以下Python库（PyTorch和TorchNPU同时也是编译依赖）：

| 依赖 | 用途 | 验证命令 |
|------|------|---------|
| PyTorch | 张量创建、golden计算、算子调用 | `python3 -c "import torch"` |
| TorchNPU | NPU设备访问 | `python3 -c "import torch_npu"` |
| pandas | CSV解析 | `python3 -c "import pandas"` |
| numpy | 数据生成与golden计算 | `python3 -c "import numpy"` |
| ml_dtypes | BF16等自定义数据类型支持 | `python3 -c "import ml_dtypes"` |
| en_dtypes | hifloat8数据类型支持 | `python3 -c "from en_dtypes import hifloat8"` |
| openpyxl | Excel格式输出支持 | `python3 -c "import openpyxl"` |
| scipy | golden计算中的科学计算 | `python3 -c "import scipy"` |

其他Python三方库依赖见`tests/framework/python/CsvOpsTestTool/requirements.txt`。

### 常见编译失败

| 错误信息 | 原因 | 解决方法 |
|---------|------|---------|
| `torch/script.h: No such file or directory` | 环境中未安装PyTorch | 安装PyTorch：`pip install torch` |
| `torch_npu/csrc/core/npu/NPUStream.h: No such file` | 环境中未安装TorchNPU | 安装TorchNPU |
| `libatb.so: undefined reference` | ABI版本不匹配 | 确认CXX ABI版本与已编译的ATB核心库一致 |

> **注意**：`build.sh`在torch未安装时仅输出`Warning: Torch is not installed!`但仍继续编译，最终在C++编译阶段报头文件缺失错误。若无需运行CSV测试框架，可使用`bash scripts/build.sh default`仅编译ATB核心库。

## 如何编译

### 完整编译流程

```shell
cd ascend-transformer-boost

# 1. 设置CANN环境变量（根据实际安装路径）
source /usr/local/Ascend/ascend-toolkit/set_env.sh

# 2. 编译测试框架（包含ATB核心库 + C++测试框架 + Python测试工具 + C++单元测试二进制）
bash scripts/build.sh testframework

# 3. 设置ATB运行环境
source output/atb/set_env.sh
```

### 增量编译

日常开发中修改代码后无需全量重编译：

```shell
bash scripts/build.sh testframework
```

> **注意**：不要删除`build/`目录，不要加`--clean-first`，增量编译即可。仅在CMake配置变更或算子内核文件（`.cce`）变动时才需要`--clean-first`，因为CMake无法自动检测内核文件变更。
>
> 特别地，若环境发生变动（如安装或更换 PyTorch 版本）导致 ABI 判别结果改变（例如从未装 PyTorch 的 `cxx_abi_1` 变为已装旧 ABI PyTorch 的 `cxx_abi_0`），需重新设置`ATB_BUILD_DEPENDENCY_PATH`为匹配的 ABI 路径，并执行`bash scripts/build.sh --clean-first testframework`全量重编译。

### 编译产物

编译完成后，关键产物位于：

| 路径 | 说明 |
|------|------|
| `output/atb/cxx_abi_{0\|1}/lib/libatb.so` | ATB核心库 |
| `output/atb/cxx_abi_{0\|1}/lib/libatb_test_framework.so` | 测试框架动态库（含OperationTorch） |
| `output/atb/cxx_abi_{0\|1}/bin/atb_unittest` | C++ 单元测试二进制 |
| `output/atb/cxx_abi_{0\|1}/bin/atb_cinterface` | 内核接口测试二进制 |
| `output/atb/cxx_abi_{0\|1}/bin/kernels_unittest` | 内核单元测试二进制 |
| `tests/framework/python/CsvOpsTestTool/` | Python测试工具（安装到output） |

## 如何编写 CSV 测试用例

### CSV用例格式

测试用例以CSV文件形式存放在`tests/apitest/opstest/csv/`目录下，以`|`作为分隔符。

#### 表头字段说明

| 字段 | 说明 | 示例 |
|------|------|------|
| CaseNum | 用例编号 | `1` |
| CaseName | 用例名称 | `ElewiseAdd` |
| OpName | 算子名称 | `ElewiseOperation` |
| OpParam | 算子参数（JSON） | `{"elewiseType":8}` |
| InNum | 输入张量数量 | `3` |
| InDType | 输入数据类型（`;`分隔） | `float16;float16;float16` |
| InFormat | 输入格式（`;`分隔） | `nd;nd;nd` |
| InShape | 输入形状（`;`分隔，维度用`,`） | `2,3;4,3;4` |
| OutNum | 输出张量数量 | `1` |
| OutDType | 输出数据类型 | `float16` |
| OutFormat | 输出格式 | `nd` |
| OutShape | 输出形状 | `2,4` |
| DataGenType | 数据生成方式 | `customize;customize;customize` |
| DataGenRange | 数据范围 | `-2,2;-2,2;-2,2` |
| InTensorFile | 输入张量文件路径（可选） | 空 |
| OutTensorFile | 输出张量文件路径（可选） | 空 |
| ExpectedError | 期望的错误码 | `NO_ERROR`或错误码 |
| TestType | 测试类型（可选） | `Function`或`Performance` |
| TestLevel | 测试级别（可选） | `Level0`/`Level1`/`Level2` |
| FromModel | 来源模型（可选） | `LLaMA-65B` |
| SocVersion | 支持的芯片型号 | `Ascend910B,Ascend310P` |

#### 数据类型枚举

| 值 | 含义 |
|----|------|
| `float16` | FP16 |
| `bf16` | BF16 |
| `float` | FP32 |
| `int8` | INT8 |
| `int32` | INT32 |
| `int64` | INT64 |
| `uint64` | UINT64 |

#### 格式枚举

| 值 | 含义 |
|----|------|
| `nd` | N维通用格式 |
| `fractal_nz` | 华为NZ分形格式 |

#### 错误码格式

格式为`阶段前缀:错误码`：

| 前缀 | 阶段 | 示例 |
|------|------|------|
| `C:` | CreateOperation（创建算子） | `C:ERROR_INVALID_PARAM` |
| `I:` | InferShape（维度推导） | `I:ERROR_INVALID_TENSOR_DIM_NUM` |
| `S:` | Setup（CANN调用） | `S:ERROR_CANN_ERROR` |
| 无前缀 | 正例 | `NO_ERROR` |

### 用例示例

#### 正例（逐元素加法）

```csv
22|ElewiseAdd|ElewiseOperation|{"elewiseType":8}|2|float16;float16|nd;nd|3,3;3,3|1|float16|nd|3,3|random;random|0,10;0,10|||NO_ERROR||||Ascend910B,Ascend310P,Ascend310B
```

#### 反例（数据类型校验错误）

```csv
23|ElewiseAddWrongDtype0|ElewiseOperation|{"elewiseType":8}|2|bool;float16|nd;nd|3,3;3,3|1|float16|nd|3,3|random;random|0,10;0,10|||I:ERROR_INVALID_TENSOR_INI_MATCH||||Ascend910B,Ascend310P,Ascend310B
```

### 编写golden函数

每个算子需在`tests/framework/python/CsvOpsTestTool/data_generation.py`中注册golden函数：

```python
class ElewiseOperation(DataGen):
    @staticmethod
    def golden(in_tensors, op_params):
        # in_tensors: list[torch.Tensor]，输入张量
        # op_params: str，从CSV的OpParam字段传入的JSON字符串
        import json
        elewise_type = json.loads(op_params)["elewiseType"]
        if elewise_type == 8:  # ELEWISE_ADD
            return [in_tensors[0] + in_tensors[1]]
        ...

    @staticmethod
    def get_op_type(op_params):
        import json
        elewise_type = json.loads(op_params)["elewiseType"]
        if elewise_type in [8, 2, 3, 4, 5, 9, 10, 15]:  # 浮点计算类
            return OpTypes.COMPUTE_FLOAT
        ...
```

### 用例设计原则

1. 覆盖所有支持的输入格式组合（ND、NZ）
2. 覆盖所有支持的数据类型（float16、bf16、int8等）
3. 覆盖边界shape（对齐/非对齐、batch=1/batch>1）
4. 包含参数校验反例，验证错误码正确性
5. 反例的`InNum`/`OutNum`可为0（不需要构造张量）
6. `SocVersion`字段标注该用例适用的芯片型号

## 如何运行 CSV 测试

### 基本命令

> 运行前需先编译测试框架，参见[如何编译](#如何编译)。以下命令假设已执行 `source output/atb/set_env.sh`。

```shell
cd ascend-transformer-boost
source output/atb/set_env.sh

# 运行某个算子的全部用例
python tests/framework/python/CsvOpsTestTool/atb_csv_ops_test.py \
    -i tests/apitest/opstest/csv/elewise.csv

# 运行指定范围的用例（1-based行号）
python tests/framework/python/CsvOpsTestTool/atb_csv_ops_test.py \
    -i tests/apitest/opstest/csv/elewise.csv -n 1:10

# 运行单个用例
python tests/framework/python/CsvOpsTestTool/atb_csv_ops_test.py \
    -i tests/apitest/opstest/csv/elewise.csv -n 22
```

### 常用参数

| 参数 | 说明 | 示例 |
|------|------|------|
| `-i` | 输入CSV文件或目录 | `-i tests/apitest/opstest/csv/elewise.csv` |
| `-n` | 用例行号（1-based，单个或范围） | `-n 22` 或 `-n 1:10`，`0`表示全部 |
| `-t` | 执行次数（性能测试用） | `-t 100` |
| `-ll` | 日志级别 | `-ll debug` |
| `-op` | 按算子名正则过滤 | `-op ElewiseOperation` |
| `-s` | 指定芯片型号 | `-s Ascend910B` |
| `-tt` | 按测试类型过滤 | `-tt Function` 或 `-tt Performance` |
| `-sv` | 跳过精度验证 | `-sv` |
| `-o` | 结果输出目录（不是文件名） | `-o ./results` |

例如，对 `elewise.csv` 使用 `-o ./results` 时，结果文件为 `./results/elewise_csvopstest_result.csv`；省略 `-o` 时，结果保存在输入 CSV 同目录。

### 性能测试

```shell
python tests/framework/python/CsvOpsTestTool/atb_csv_ops_test.py \
    -i tests/apitest/opstest/csv/elewise.csv \
    -tt Performance -t 400
```

### 多卡测试

对于需要多卡的算子（如AllGather），使用`-ws`指定卡数：

```shell
python tests/framework/python/CsvOpsTestTool/atb_csv_ops_test.py \
    -i tests/apitest/opstest/csv/all_gather.csv -ws 4
```

### 关于`-n`参数的注意事项

`-n`匹配的是**CSV数据行号（1-based）**，不是`CaseNum`字段的值。删除中间用例后后续行号会前移，建议通过实际文件行数确认目标用例。传入`0`表示运行全部用例。

### 日志排查

测试失败时，可通过以下方式排查：

```shell
# 查看ATB运行日志
strings $ASCEND_PROCESS_LOG_PATH/atb/atb_*.log | grep -i "error"

# 查看CANN底层错误
grep -a "ERROR" $ASCEND_PROCESS_LOG_PATH/debug/plog/plog-*.log
```

## 运行 C++ 单元测试

C++ 单元测试基于 gtest，用例以 C++ 编写（位于 `tests/unittest/`、`tests/cinterface/` 目录），不依赖上文 CSV 测试框架及其 Python 运行依赖，所需依赖由构建命令自动准备。测试通过以下命令构建并执行，测试二进制由命令**自动运行**，请勿手动直接执行：

| 命令 | 构建并自动运行的测试 | 对应二进制 |
|------|--------------------|-----------|
| `bash scripts/build.sh unittest` | 内核接口测试、单元测试 | `atb_cinterface`、`atb_unittest` |
| `bash scripts/build.sh kernelunittest` | 内核单元测试 | `kernels_unittest` |

命令执行时会自动完成运行测试所需的环境配置（包括将 PyTorch 的 lib 目录加入 `LD_LIBRARY_PATH` 等），无需手动设置。

说明：

- 日常增量运行直接使用上述命令即可，无需加 `--clean-first`（仅在 CMake 配置变更或 ABI 变化时才需要）
- 首次执行上述命令完成测试二进制（`atb_cinterface`、`atb_unittest` 或 `kernels_unittest`）的构建与安装后，后续仅需运行测试时可追加 `--skip_build` 跳过编译：

```shell
bash scripts/build.sh unittest --skip_build
bash scripts/build.sh kernelunittest --skip_build
```

## 附录：Python测试方式（非CSV）

对于不适合CSV格式的复杂场景，可直接编写Python测试类（基于`tests/apitest/opstest/python/operations/<OP名称>/`目录）。以下以逐元素加法为例：

```python
import sys
import os
import unittest
import torch
import torch_npu

sys.path.append(os.path.join(os.path.dirname(__file__), "../"))
import operation_test  # NOQA: E402

OP_NAME = "ElewiseOperation"

class TestElewiseAdd(operation_test.OperationTest):
    def golden_calc(self, in_tensors):
        return [in_tensors[0] + in_tensors[1]]

    def test_2d_half(self):
        self.execute(OP_NAME, {"elewiseType": 8}, [torch.randn(
            1024, 1024).npu().half(), torch.randn(1024, 1024).npu().half()])

    def test_broadcast_half(self):
        self.execute(OP_NAME, {"elewiseType": 8}, [torch.randn(
            1024, 1024).npu().half(), torch.randn(1024).npu().half()])

if __name__ == '__main__':
    unittest.main()
```

执行（运行前需先编译测试框架，参见[如何编译](#如何编译)）：

```shell
# 将上述代码保存为 tests/apitest/opstest/python/operations/my_elewise_op/test_my_op.py，然后运行：
source output/atb/set_env.sh
python tests/apitest/opstest/python/operations/my_elewise_op/test_my_op.py
```
