#
# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# This program is free software, you can redistribute it and/or modify it under the terms and conditions of
# CANN Open Software License Agreement Version 2.0 (the "License").
# Please refer to the License for details. You may not use this file except in compliance with the License.
# THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
# INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE in the root of the software repository for the full text of the License.
#

import unittest

import torch
import torch_atb


class TestSliceUint32(unittest.TestCase):
    def test_uint32_input_and_output(self):
        if "ascend950" not in torch.npu.get_device_name().lower():
            self.skipTest("ATB uint32 Slice is covered on Ascend950")

        input_cpu = torch.tensor([1, 2**31 + 3, 2**32 - 2, 7], dtype=torch.uint32)
        input_npu = input_cpu.npu()
        operation = torch_atb.Operation(torch_atb.SliceParam([1], [2]))

        outputs = operation.forward([input_npu])

        self.assertEqual(len(outputs), 1)
        self.assertEqual(outputs[0].dtype, torch.uint32)
        self.assertTrue(torch.equal(outputs[0].cpu(), input_cpu[1:3]))


if __name__ == "__main__":
    unittest.main()
