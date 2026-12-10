/*
 * Copyright (c) 2024 Huawei Technologies Co., Ltd.
 * This program is free software, you can redistribute it and/or modify it under the terms and conditions of
 * CANN Open Software License Agreement Version 2.0 (the "License").
 * Please refer to the License for details. You may not use this file except in compliance with the License.
 * THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
 * INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
 * See LICENSE in the root of the software repository for the full text of the License.
 */
#include "asdops/params/zeroslike.h"
#include "mki/base/operation_base.h"
#include "mki/utils/log/log.h"
#include "mki_loader/op_register.h"

namespace AsdOps {
using namespace Mki;

class ZerosLikeOperation : public OperationBase {
public:
    explicit ZerosLikeOperation(const std::string &opName) noexcept : OperationBase(opName) {}

    Kernel *GetBestKernel(const LaunchParam &launchParam) const override
    {
        MKI_CHECK(IsConsistent(launchParam), "Failed to check consistent", return nullptr);
        auto dtype = launchParam.GetInTensor(0).desc.dtype;
        if (dtype == TENSOR_DTYPE_FLOAT) {
            return GetKernelByName("ZerosLikeF32Kernel");
        } else {
            return nullptr;
        }
    }

protected:
    Status InferShapeImpl(const LaunchParam &launchParam, SVector<Tensor> &outTensors) const override
    {
        TensorDType dtype = launchParam.GetInTensor(0).desc.dtype;
        TensorFormat format = launchParam.GetInTensor(0).desc.format;
        SVector<int64_t> dims = launchParam.GetInTensor(0).desc.dims;
        MKI_CHECK(dtype == TENSOR_DTYPE_FLOAT, "input tensor dtype is invalid: " << dtype,
                  return Status::FailStatus(ERROR_INFERSHAPE_ERROR, "input tensor dtype should be float32"));
        MKI_CHECK(format == TENSOR_FORMAT_ND, "input tensor format is invalid: " << format,
                  return Status::FailStatus(ERROR_INFERSHAPE_ERROR, "input tensor format should be ND"));
        MKI_CHECK(launchParam.GetParam().Type() == typeid(OpParam::ZerosLike), "OpParam is invalid",
                  return Status::FailStatus(ERROR_INFERSHAPE_ERROR, "OpParam is invalid"));

        outTensors[0].desc = {dtype, format, dims, {}, 0};
        // check tensor num
        return Status::OkStatus();
    }
};
REG_OPERATION(ZerosLikeOperation);
} //    namespace AsdOps
