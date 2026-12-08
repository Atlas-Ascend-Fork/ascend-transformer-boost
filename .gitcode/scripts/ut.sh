#!/bin/bash
#
# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# This program is free software, you can redistribute it and/or modify it under the terms and conditions of
# CANN Open Software License Agreement Version 2.0 (the "License").
# Please refer to the License for details. You may not use this file except in compliance with the License.
# THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
# INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE in the root of the software repository for the full text of the License.
#

set -ex

source ${WORKSPACE}/common.sh
check_docs_changes ${WORKSPACE}/pr_filelist.txt

cd ${WORKSPACE}

source /usr/local/Ascend/ascend-toolkit/set_env.sh
export LD_LIBRARY_PATH=$LD_LIBRARY_PATH:${ASCEND_HOME_PATH}/$(uname -i)-linux/devlib
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64:/usr/local/Ascend/driver/lib64/common:/usr/local/Ascend/driver/lib64/driver:$LD_LIBRARY_PATH
export PATH=$PATH:/opt/buildtools/python-3.10.2/bin
export LD_LIBRARY_PATH=/opt/buildtools/python-3.10.2/lib/python3.10/site-packages/torch_npu/lib:/opt/buildtools/python-3.10.2/lib/python3.10/site-packages/torch/lib:${LD_LIBRARY_PATH}
export LD_LIBRARY_PATH=/usr/local/Ascend/cann/$(arch)-linux/lib64:${LD_LIBRARY_PATH}
export TORCH_DEVICE_BACKEND_AUTOLOAD=0
export ATB_BUILD_DEPENDENCY_PATH=${ATB_HOME_PATH}
unset ASCEND_RT_VISIBLE_DEVICES

pip3 uninstall torch-atb -y

scheduler_args=(
    --branch "${TARGET_BRANCH}"
    --profile "${UT_PROFILE:-910b}"
    --shard-count "${UT_SHARD_COUNT:-2}"
)
if [ -n "${UT_SHARD_INDEX+x}" ]; then
    scheduler_args+=(--shard-index "${UT_SHARD_INDEX}")
fi

python ${WORKSPACE}/atb_scheduler.py "${scheduler_args[@]}"

ret=$?
if [ $ret -ne 0 ]; then
    echo "run ut fail"
    exit 1
fi
exit 0
