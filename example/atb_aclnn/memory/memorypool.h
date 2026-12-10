/*
 * Copyright (c) 2025 Huawei Technologies Co., Ltd.
 * This program is free software, you can redistribute it and/or modify it under the terms and conditions of
 * CANN Open Software License Agreement Version 2.0 (the "License").
 * Please refer to the License for details. You may not use this file except in compliance with the License.
 * THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
 * INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
 * See LICENSE in the root of the software repository for the full text of the License.
 */
#ifndef MEMORYPOOL_H
#define MEMORYPOOL_H

#include <vector>
#include <unordered_map>
#include <mutex>
#include <atomic>
#include "memory_env.h"

// Device内存池
class MemoryPool {
public:
    explicit MemoryPool(size_t poolSize);
    ~MemoryPool();

    // 分配内存块
    void AllocateBlock(uint32_t size, int &blockId);

    // 释放内存块
    void FreeBlock(int blockId);

    // 获取内存块的物理地址
    void GetBlockPtr(int blockId, void *&addr);

private:
    // 生成内存块索引
    uint64_t GenerateBlocksId();

    std::atomic<uint64_t> id_ = 0;
    std::mutex blockMutex_;
    void *baseMemPtr_ = nullptr;
    void *curMemPtr_ = nullptr;
    int64_t remainSize_ = 0;
    std::unordered_map<int, MemoryBlock> freeBlocks_;
    std::unordered_map<int, MemoryBlock> usedBlocks_;
};

#endif
