/*
 * Copyright (c) 2025 Huawei Technologies Co., Ltd.
 * This program is free software, you can redistribute it and/or modify it under the terms and conditions of
 * CANN Open Software License Agreement Version 2.0 (the "License").
 * Please refer to the License for details. You may not use this file except in compliance with the License.
 * THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
 * INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
 * See LICENSE in the root of the software repository for the full text of the License.
 */
#include "atb/utils/atb_acl_op_executor.h"
#include "atb/utils/log.h"

namespace atb {
atbAclOpExecutor::atbAclOpExecutor(aclOpExecutor *executor) : executor_(executor)
{
    if (executor_ != nullptr) {
        aclnnStatus ret = aclSetAclOpExecutorRepeatable(executor_);
        repeatable_ = (ret == ACL_SUCCESS);
        ATB_LOG(INFO) << "atbAclOpExecutor construct, set repeatable return: " << ret
                      << ", repeatable: " << (ret == ACL_SUCCESS);
    }
}

atbAclOpExecutor::~atbAclOpExecutor()
{
    if (executor_ != nullptr) {
        if (repeatable_) {
            aclnnStatus ret = aclDestroyAclOpExecutor(executor_);
            ATB_LOG(INFO) << "atbAclOpExecutor destruct, destroy executor return: " << ret;
        }
        executor_ = nullptr;
    }
}

aclOpExecutor *atbAclOpExecutor::Get() const
{
    return executor_;
}

bool atbAclOpExecutor::IsRepeatable() const
{
    return repeatable_;
}
} // namespace atb
