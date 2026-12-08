#
# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# This program is free software, you can redistribute it and/or modify it under the terms and conditions of
# CANN Open Software License Agreement Version 2.0 (the "License").
# Please refer to the License for details. You may not use this file except in compliance with the License.
# THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
# INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE in the root of the software repository for the full text of the License.
#

import ast
import argparse
import csv
import importlib.util
import json
import logging
import os
import pathlib
import re
import shutil
import uuid

from atb_common import (
    deepseek_op_list,
    deepseek_op_dict,
    torch_atb_op_test_dict,
    SINGLE_GROUP_DEVICES,
    capitalize_first_letter,
    read_diff_file_list,
    get_op_from_header_file,
    build_ops_dict,
    run_test_cmd,
    shell_source,
    install_torch_atb,
    run_group_serial,
    run_legacy_two_groups,
    run_n_groups,
)


def is_aarch64():
    import platform

    return platform.machine() == 'aarch64'


COMM_OPS = {
    "all_gather",
    "all_gatherv",
    "all_reduce",
    "all_to_all",
    "all_to_allv",
    "all_to_allvv2",
    "broadcast",
    "linear_parallel",
    "recv",
    "reduce_scatter",
    "reduce_scatterv",
    "send",
}


def _split_round_robin(tasks, n):
    groups = [[] for _ in range(n)]
    for i, task in enumerate(tasks):
        groups[i % n].append(task)
    return groups


def _split_balanced(tasks, n, weight_of):
    groups = [[] for _ in range(n)]
    loads = [0] * n
    for task in sorted(tasks, key=lambda t: -weight_of(t)):
        i = loads.index(min(loads))
        groups[i].append(task)
        loads[i] += weight_of(task)
    return groups


def _split_pool_to_buckets(pool, caps):
    buckets = [[] for _ in caps]
    loads = [0.0] * len(caps)
    for weight, kind, item in sorted(pool, key=lambda x: -x[0]):
        i = min(range(len(caps)), key=lambda k: loads[k] / caps[k] if caps[k] > 0 else float("inf"))
        buckets[i].append((weight, kind, item))
        loads[i] += weight
    return buckets


DUAL_STREAM_DEVICES = "0,1"
SHARD_DEVICES = [(DUAL_STREAM_DEVICES, "2", "3"), ("0", "1", "2", "3")]
USE_THREE_STREAM_SCHEDULER = True


_SMOKE_WEIGHT = {
    ("pythontest", "MultiLatentAttentionOperation"): 4.5,
    ("pythontest", "PagedAttentionOperation"): 2,
    ("pythontest", "LinearOperation"): 0.5,
    ("pythontest", "FusedAddTopkDivOperation"): 0.3,
    ("pythontest", "GatingOperation"): 0.3,
    ("pythontest", "RopeQConcatOperation"): 0.3,
}


def _smoke_task_weight(entry):
    label = entry[1]
    for (kind, op), weight in _SMOKE_WEIGHT.items():
        if f"smoke {kind} for {op}" == label:
            return weight
    return 0.2


def analyze_diff(args):
    diff_file_list = read_diff_file_list(args)
    run_all_test = False
    run_all_torch_atb_test = False
    run_all_csvtest = False
    run_all_pythontest = False
    no_need_run_test = True
    run_mixops_pythontest = False
    run_unit_test = False

    ops = set()
    torch_atb_ops_to_test = set()
    op_dict = build_ops_dict()
    diff_python_layers_test_files = []
    diff_torch_atb_op_test_files = []
    diff_torch_atb_graph_test_files = []

    if diff_file_list:
        diff_file_list = diff_file_list.split('\n')
        for file in diff_file_list:
            if (
                file.startswith("include/atb/infer_op_params.h")
                or file.startswith("include/atb/train_op_params.h")
                or file.startswith("src/include/asdops")
                or file.startswith("src/include/atbops")
            ):
                ops = ops.union(get_op_from_header_file(file))
                no_need_run_test = False
                continue
            elif (
                re.search(r'/param_to_json\.\w+', file)
                or re.search(r'/param_compare\.\w+', file)
                or re.search(r'/runner_type\.\w+', file)
                or re.search(r'/testcase_example.csv', file)
                or re.search(r'\.md$', file)
            ):
                continue
            elif file.startswith("src/kernels/include/lcal") or file.startswith("comm/lcal"):
                no_need_run_test = False
                run_all_test = False
                ops.add("allgather")
                ops.add("allreduce")
                ops.add("broadcast")
                ops.add("reducescatter")
                ops.add("linearparallel")
                ops.add("alltoallv")
                ops.add("alltoallvv2")
                ops.add("alltoall")
            elif (
                file.startswith("include/atb/")
                or file.startswith("scripts/set_env")
                or file.startswith("src/atb/")
                or file.startswith("src/include/atb/")
                or file.startswith("src/kernels/tbe_adapter/")
                or file.startswith("src/kernels/CMakeLists.txt")
            ):
                run_all_test = True
                no_need_run_test = False
                break
            elif file.startswith("src/ops/ops_infer") or file.startswith("src/ops/ops_train"):
                op = file.split("/")[3].replace('_', '').lower()
                if op not in ops:
                    ops.add(op)
                    logging.info(f"ops from src/ops/ops_infer/ or src/ops/ops_train/ files are: {op}")
                if op in torch_atb_op_test_dict:
                    torch_atb_ops_to_test.add(op)
                    logging.info(f"op {op} has torch_atb binding, will run torch_atb test")
                no_need_run_test = False
                continue
            elif file.startswith("src/torch_atb"):
                run_all_torch_atb_test = True
                no_need_run_test = False
                continue
            elif file.startswith("tests/unittest/"):
                no_need_run_test = False
                continue
            elif file.startswith("tests/cinterface/"):
                no_need_run_test = False
                run_unit_test = True
                continue
            elif file.startswith("tests/framework/python/CsvOpsTestTool/"):
                if file.endswith("data_generation.py"):
                    continue
                else:
                    run_all_csvtest = True
                    no_need_run_test = False
                    continue
            elif file.startswith("tests/apitest/opstest/csv/"):
                op = file.split('/')[4].replace('_', '').split('.')[0].lower()
                raw_op_name = file.split('/')[4]
                if op not in op_dict.keys():
                    logging.error(f"file name {raw_op_name} should be the same as corresponding op folder name")
                    exit(1)
                if op not in ops:
                    ops.add(op)
                    logging.info(f"ops from tests/apitest/opstest/csv are: {op_dict[op]}")
                no_need_run_test = False
                continue
            elif file.startswith("tests/apitest/opstest/python/operations/"):
                if file.endswith('operation_test.py'):
                    run_all_pythontest = True
                    no_need_run_test = False
                    continue
                op = file.split('/')[5].replace('_', '').lower()
                raw_op_name = file.split('/')[5]
                if op not in op_dict.keys():
                    logging.error(f"folder name {raw_op_name} should be the same as corresponding op folder name")
                    exit(1)
                if op not in ops:
                    ops.add(op)
                    logging.info(f"ops from python/operations are: {op_dict[op]}")
                no_need_run_test = False
                continue
            elif file.startswith("tests/apitest/opstest/python/layers/"):
                if file.split('/')[5] not in diff_python_layers_test_files and file.split('/')[5] != 'chatglm6b':
                    diff_python_layers_test_files.append(file)
                    logging.info(f"ops from python/layers are: {file.split('/')[5]}")
                no_need_run_test = False
                continue
            elif file.startswith("tests/apitest/torch_atb_test/op_test/"):
                diff_torch_atb_op_test_files.append(file)
                op_test_dir = file.split('/')[5]
                torch_atb_ops_to_test.add(op_test_dir)
                logging.info(f"torch atb op test dir: {op_test_dir}")
                no_need_run_test = False
                continue
            elif file.startswith("tests/apitest/torch_atb_test/graph_test/"):
                diff_torch_atb_graph_test_files.append(file)
                run_all_torch_atb_test = True
                logging.info("torch atb graph test changed, will run all torch_atb tests")
                no_need_run_test = False
                continue
            elif file.startswith("src/kernels/mixkernels/"):
                op = file.split("/")[3].replace('_', '').lower()
                if op in ["multilatentattention"]:
                    ops.add("mla")
                    logging.info(f"mixops from mixops files are: {op}")
                mixops = {"kvcache", "pagedattention", "rope", "unpadflashattention", "unpadflashattentionnz"}
                if op in mixops:
                    if op == "unpadflashattention" and "fa_common.cce" not in file:
                        ops.add("flashattention")
                        ops.add("attention")
                    elif op == "unpadflashattentionnz":
                        ops.add("flashattentionnz")
                        ops.add("attention")
                    elif op == "kvcache":
                        ops.add("KVCache")
                    else:
                        ops.add(op)
                    logging.info(f"mixops from mixops files are: {op}")
                    run_unit_test = True
                if op not in ops:
                    ops.add(op)
                    logging.info(f"mixops from mixops files are: {op}")
                if op in torch_atb_op_test_dict:
                    torch_atb_ops_to_test.add(op)
                    logging.info(f"op {op} has torch_atb binding, will run torch_atb test")
                no_need_run_test = False
                run_mixops_pythontest = True
                continue
            elif file.startswith("src/kernels/kernels/"):
                op = file.split("/")[3].replace('_', '').lower()
                if op not in ops:
                    ops.add(op)
                    logging.info(f"ops from mixops files are: {op}")
                if op in torch_atb_op_test_dict:
                    torch_atb_ops_to_test.add(op)
                    logging.info(f"op {op} has torch_atb binding, will run torch_atb test")
                run_unit_test = True
                no_need_run_test = False
                continue
            elif file.startswith("tests/unittest/kernels"):
                op = file.split("/")[3].replace('_', '').lower()
                if op not in ops and op != "mix":
                    ops.add(op)
                    logging.info(f"mixops from mixops files are: {op}")
                if op not in ops and op == "mix":
                    op = file.split("/")[3].replace('_', '').lower()
                    if op == "attention" and op == "attentionnz" and op == "pagedattention":
                        ops.add("attention")
                    else:
                        ops.add(op)
                    logging.info(f"mixops from mixops files are: {op}")
                run_unit_test = True
                no_need_run_test = False
                continue
            elif file.startswith("tests/apitest/kerneltest/mix"):
                raw_op_name = file.split('/')[4]
                op = raw_op_name[len("test_") : -len(".py")]
                op = op.replace('_', '').lower()
                if op not in ops:
                    ops.add(op)
                    logging.info(f"ops from python/operations are: {op_dict[op]}")
                run_mixops_pythontest = True
                no_need_run_test = False
                continue
            elif (
                file.startswith("tests/apitest/kerneltest/")
                and not file.startswith("tests/apitest/kerneltest/optest.sh")
                and not file.startswith("tests/apitest/kerneltest/tensor_file.py")
            ):
                op = file.split('/')[3].replace('_', '').lower()
                raw_op_name = file.split('/')[3]
                if op not in op_dict.keys() and op != "mix":
                    logging.error(f"folder name {raw_op_name} should be the same as corresponding op folder name")
                    exit(1)
                if op not in ops:
                    ops.add(op)
                    logging.info(f"ops from python/operations are: {op_dict[op]}")
                no_need_run_test = False
                continue

    logging.info("--------------------------------------------------------------------------------------------------")
    logging.info(f"ops to run tests are: {ops}")
    logging.info(f"ops to run torch_atb test are: {torch_atb_ops_to_test}")
    logging.info(f"run_all_torch_atb_test: {run_all_torch_atb_test}")
    csv_info = "\n"
    python_info = "\n"
    pythonl_info = "\n"
    torch_atb_info = "\n"
    for op in ops:
        if op in op_dict.keys():
            csv_path = f"{os.getcwd()}/tests/apitest/opstest/csv/{op_dict[op]}.csv"
            if os.path.exists(csv_path):
                csv_info += f"      {op_dict[op]}\n"
            python_path = f"{os.getcwd()}/tests/apitest/opstest/python/operations/{op_dict[op]}"
            if os.path.exists(python_path):
                python_info += f"      {op_dict[op]}\n"
    for x in diff_python_layers_test_files:
        pythonl_info += f"      {x}\n"
    for op in torch_atb_ops_to_test:
        if op in torch_atb_op_test_dict:
            torch_atb_info += f"      {op} -> {torch_atb_op_test_dict[op]}\n"
    logging.info(f"op needs to run csv test is: {csv_info}")
    logging.info(f"op needs to run python operations test is: {python_info}")
    logging.info(f"op needs to run python layers test is: {pythonl_info}")
    logging.info(f"op needs to run torch_atb test is: {torch_atb_info}")

    return {
        "run_all_test": run_all_test,
        "run_all_torch_atb_test": run_all_torch_atb_test,
        "run_all_csvtest": run_all_csvtest,
        "run_all_pythontest": run_all_pythontest,
        "no_need_run_test": no_need_run_test,
        "run_mixops_pythontest": run_mixops_pythontest,
        "run_unit_test": run_unit_test,
        "ops": ops,
        "torch_atb_ops_to_test": torch_atb_ops_to_test,
        "op_dict": op_dict,
        "diff_python_layers_test_files": diff_python_layers_test_files,
        "diff_torch_atb_graph_test_files": diff_torch_atb_graph_test_files,
    }


def build_legacy_csvtest_all_cmd():
    cmd = [
        "bash",
        f"{os.getcwd()}/scripts/build.sh",
        "csvopstest",
        "--skip_build",
        f"--csvopstest_options=-i {os.getcwd()}/tests/apitest/opstest/csv/ -o {os.getcwd()}/output/atb/csvopstest -tt Function",
    ]
    return (cmd, "all csvtest")


def build_csvtest_ops_cmd(ops, op_dict):
    cmds = []
    for op in ops:
        if op in op_dict.keys():
            csv_path = f"{os.getcwd()}/tests/apitest/opstest/csv/{op_dict[op]}.csv"
            if os.path.exists(csv_path):
                cmd = [
                    "bash",
                    f"{os.getcwd()}/scripts/build.sh",
                    "csvopstest",
                    f"--csvopstest_options= -i {csv_path}",
                    "--skip_build",
                ]
                cmds.append((cmd, f"csv test for {op_dict[op]}"))
            if op in deepseek_op_dict:
                for _, _, files in os.walk(f"{os.getcwd()}/tests/high_level_test/{deepseek_op_dict[op]}/Smoke/"):
                    for filename in files:
                        if filename.endswith('.csv'):
                            smoke_csv_path = (
                                f"{os.getcwd()}/tests/high_level_test/{deepseek_op_dict[op]}/Smoke/{filename}"
                            )
                            cmd = [
                                "bash",
                                f"{os.getcwd()}/scripts/build.sh",
                                "csvopstest",
                                f"--csvopstest_options= -i {smoke_csv_path}",
                                "--skip_build",
                            ]
                            cmds.append((cmd, f"csv smoke test for {deepseek_op_dict[op]}"))
    return cmds


def build_legacy_pythontest_all_cmd():
    cmd = ["bash", f"{os.getcwd()}/scripts/build.sh", "pythontest", "--skip_build"]
    return (cmd, "all pythontest")


def build_pythontest_ops_cmd(ops, op_dict):
    cmds = []
    for op in ops:
        if op in op_dict.keys():
            python_path = f"{os.getcwd()}/tests/apitest/opstest/python/operations/{op_dict[op]}"
            if os.path.exists(python_path):
                cmd = ["python3", "-m", "unittest", "discover", "-s", python_path, "-p", "test*.py"]
                cmds.append((cmd, f"pythontest for {op_dict[op]}"))
    return cmds


def build_legacy_torchatbtest_all_cmd():
    cmd = ["bash", f"{os.getcwd()}/scripts/build.sh", "torchatbtest", "--skip_build", "--torch_atb_gcc_path=/usr/bin"]
    return (cmd, "all torchatbtest")


def build_torchatbtest_ops_cmd(torch_atb_ops_to_test):
    cmds = []
    for op in torch_atb_ops_to_test:
        if op in torch_atb_op_test_dict:
            test_dir = torch_atb_op_test_dict[op]
            test_path = f"{os.getcwd()}/tests/apitest/torch_atb_test/op_test/{test_dir}"
            if os.path.exists(test_path):
                cmd = ["python3", "-m", "unittest", "discover", "-s", test_path, "-p", "test*.py"]
                cmds.append((cmd, f"torch_atb test for {op}"))
    return cmds


def build_legacy_smoke_test_cmds():
    cmds = []
    for deepseek_op in deepseek_op_list:
        smoke_testcase_path = f"{os.getcwd()}/tests/high_level_test/{deepseek_op}/Smoke/"
        if os.path.exists(smoke_testcase_path):
            cmd = ["python3", "-m", "unittest", "discover", "-s", smoke_testcase_path, "-p", "test*.py"]
            cmds.append((cmd, f"smoke pythontest for {deepseek_op}"))
            for _, _, files in os.walk(smoke_testcase_path):
                for filename in files:
                    if filename.endswith('.csv'):
                        csv_path = os.path.join(smoke_testcase_path, filename)
                        cmd = [
                            "bash",
                            f"{os.getcwd()}/scripts/build.sh",
                            "csvopstest",
                            f"--csvopstest_options= -i {csv_path}",
                            "--skip_build",
                        ]
                        cmds.append((cmd, f"smoke csvtest for {deepseek_op}"))
    return cmds


def build_smoke_pytest_cmds():
    cmds = []
    for deepseek_op in deepseek_op_list:
        smoke_testcase_path = f"{os.getcwd()}/tests/high_level_test/{deepseek_op}/Smoke/"
        if os.path.exists(smoke_testcase_path):
            cmd = ["python3", "-m", "unittest", "discover", "-s", smoke_testcase_path, "-p", "test*.py"]
            cmds.append((cmd, f"smoke pythontest for {deepseek_op}"))
    return cmds


def list_csv_files():
    csv_dir = f"{os.getcwd()}/tests/apitest/opstest/csv"
    files = []
    for filename in sorted(os.listdir(csv_dir)):
        if not filename.endswith('.csv'):
            continue
        if '_csvopstest_' in filename or 'tmp' in filename:
            continue
        op = filename[:-4]
        files.append((os.path.join(csv_dir, filename), f"csvtest for {op}", op in COMM_OPS))
    return files


def list_smoke_csv_files():
    files = []
    for deepseek_op in deepseek_op_list:
        smoke_testcase_path = f"{os.getcwd()}/tests/high_level_test/{deepseek_op}/Smoke/"
        if not os.path.exists(smoke_testcase_path):
            continue
        for _, _, fs in os.walk(smoke_testcase_path):
            for filename in sorted(fs):
                if not filename.endswith('.csv'):
                    continue
                if '_csvopstest_' in filename or 'tmp' in filename:
                    continue
                files.append((os.path.join(smoke_testcase_path, filename), f"smoke csvtest for {deepseek_op}", False))
    return files


def _is_python_test_file(path):
    try:
        with open(path, "r", encoding="utf-8") as source:
            tree = ast.parse(source.read())
    except (OSError, SyntaxError, UnicodeDecodeError):
        return False
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(
            isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and method.name.startswith("test")
            for method in node.body
        ):
            continue
        if any("OperationTest" in ast.unparse(base) or "TestCase" in ast.unparse(base) for base in node.bases):
            return True
    return False


def list_python_op_files():
    ops_root = f"{os.getcwd()}/tests/apitest/opstest/python/operations"
    files = []
    for op_dir in sorted(os.listdir(ops_root)):
        dir_path = os.path.join(ops_root, op_dir)
        if not os.path.isdir(dir_path) or not os.path.isfile(os.path.join(dir_path, "__init__.py")):
            continue
        for root, _, filenames in os.walk(dir_path):
            for filename in sorted(filenames):
                path = os.path.join(root, filename)
                if filename.endswith(".py") and "test" in filename and _is_python_test_file(path):
                    files.append((path, f"pythontest for {os.path.relpath(path, ops_root)}", op_dir in COMM_OPS))
    return files


def list_smoke_pytest_files():
    files = []
    for deepseek_op in deepseek_op_list:
        smoke_root = os.path.join(os.getcwd(), "tests", "high_level_test", deepseek_op, "Smoke")
        if not os.path.isdir(smoke_root):
            continue
        for root, _, filenames in os.walk(smoke_root):
            for filename in sorted(filenames):
                path = os.path.join(root, filename)
                if filename.startswith("test") and filename.endswith(".py") and _is_python_test_file(path):
                    files.append((path, f"smoke pythontest for {os.path.relpath(path, os.getcwd())}", False))
    return files


def _reset_shard_dir(root, name):
    shard_dir = os.path.join(root, name)
    shutil.rmtree(shard_dir, ignore_errors=True)
    os.makedirs(shard_dir, exist_ok=True)
    return shard_dir


def _op_dir_weight(item):
    label = item[1]
    op = label.rsplit(" for ", 1)[-1]
    return {"self_attention": 28.3, "paged_attention": 11}.get(op, 0.5)


def _single_csv_weight(item):
    label = item[1]
    op = label.rsplit(" for ", 1)[-1]
    return {
        "linear": 16.7,
        "paged_cache_load": 8.3,
        "gather": 4.0,
        "grouped_matmul_with_routing": 2.4,
        "self_attention": 1.9,
        "activation": 1.9,
        "dynamic_ntk": 1.5,
        "reshape_and_cache_omni": 1.7,
        "reshape_and_cache": 1.4,
        "rms_norm": 1.4,
        "laser_attention": 1.0,
        "gmm_deq_swiglu_quant_gmm_deq": 0.9,
        "mm_deq_swiglu_quant_mm_deq": 0.7,
        "laser_attention_grad": 0.6,
        "scatter_elements_v2": 0.6,
        "index_add": 0.4,
        "linear_sparse": 0.4,
        "paged_attention": 0.3,
        "elewise": 0.3,
        "kv_cache": 0.3,
        "relay_attention": 0.3,
        "layer_norm": 0.2,
        "rope_q_concat": 0.2,
        "cumsum": 0.2,
    }.get(op, 0.2)


def _smoke_csv_weight(item):
    name = os.path.basename(item[0])
    return {
        "LinearOperation_TestCase_DeepSeek.csv": 10,
        "PagedAttenstionOperation_TestCase.csv": 0.7,
        "LinearOperation_TestCase.csv": 0.4,
    }.get(name, 0.1)


def _copy_files_to_shards(root, shard_names, items, weight_of=None):
    if weight_of:
        groups = _split_balanced(items, len(shard_names), weight_of)
    else:
        groups = _split_round_robin(items, len(shard_names))
    dirs = []
    for name, group in zip(shard_names, groups):
        if not group:
            continue
        shard_dir = _reset_shard_dir(root, name)
        for src, _ in group:
            shutil.copy2(src, os.path.join(shard_dir, os.path.basename(src)))
        dirs.append(shard_dir)
    return dirs


def _load_file_weights(profile):
    weight_file = os.path.join(os.getcwd(), ".gitcode", "scripts", f"ut_weights_{profile}.csv")
    weights = {}
    with open(weight_file, "r", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            weights[(row["kind"], row["file"])] = float(row["weight_seconds"])
    return weights


def _weight_key(kind, item):
    path = item[0]
    if kind == "smoke_csv":
        return "csv", f"tests/apitest/opstest/csv/{os.path.basename(path)}"
    if kind == "smoke_py":
        kind = "python"
    return kind, os.path.relpath(path, os.getcwd()).replace(os.sep, "/")


def _file_weight(weights, kind, item):
    value = weights.get(_weight_key(kind, item), 0.1 if kind in ("csv", "smoke_csv", "torchatb") else 0.05)
    return max(value, 0.001)


def _shard_lane_offsets(shard_count):
    offsets = []
    offset = 0
    for shard in range(shard_count):
        end = offset + len(SHARD_DEVICES[shard])
        offsets.append((offset, end))
        offset = end
    return offsets


def _schedule_file_pool(pool, shard_count):
    if shard_count != len(SHARD_DEVICES):
        raise ValueError(f"Expected {len(SHARD_DEVICES)} shards, got {shard_count}")
    offsets = _shard_lane_offsets(shard_count)
    lanes = [[] for _ in range(offsets[-1][1])]
    loads = [0.0] * len(lanes)
    shard_loads = [0.0] * shard_count
    dual_lanes = [offsets[0][0]]
    single_lanes = []
    lane_shards = {}
    for shard, (start, end) in enumerate(offsets):
        for lane in range(start, end):
            lane_shards[lane] = shard
            if lane not in dual_lanes:
                single_lanes.append(lane)
    for entry in sorted(pool, key=lambda value: (-value[0], value[3])):
        weight, _, _, _, dual = entry
        allowed = dual_lanes if dual else single_lanes
        lane = min(allowed, key=lambda index: (shard_loads[lane_shards[index]], loads[index], index))
        lanes[lane].append(entry)
        loads[lane] += weight
        shard_loads[lane_shards[lane]] += weight
    return lanes, loads, shard_loads


def build_torchatbtest_all_tasks():
    torch_atb_root = f"{os.getcwd()}/tests/apitest/torch_atb_test"
    apitest_root = f"{os.getcwd()}/tests/apitest"
    dual, single = [], []
    for testdir in sorted(os.listdir(torch_atb_root)):
        dir_path = os.path.join(torch_atb_root, testdir)
        if not testdir.endswith('_test') or not os.path.isdir(dir_path):
            continue
        for root, _, files in os.walk(dir_path):
            for filename in sorted(files):
                if not filename.endswith('_test.py'):
                    continue
                op_dir = os.path.basename(root)
                cmd = ["python3", "-m", "unittest", "discover", "-s", apitest_root, "-p", filename, "-v"]
                entry = (cmd, f"torchatbtest for {filename}", torch_atb_root)
                if op_dir in COMM_OPS or "multirank" in filename:
                    dual.append(entry)
                else:
                    single.append(entry)
    return dual, single


def _torch_source_path(task):
    filename = task[1].removeprefix("torchatbtest for ")
    matches = list(pathlib.Path(os.getcwd(), "tests", "apitest", "torch_atb_test").rglob(filename))
    return str(matches[0]) if len(matches) == 1 else None


def build_python_layers_cmds(diff_python_layers_test_files, op_dict, run_mixops_pythontest):
    cmds = []
    for pytest_file in diff_python_layers_test_files:
        cmd = ["python", f"{os.getcwd()}/{pytest_file}"]
        cmds.append((cmd, f"pythontest for {pytest_file}"))
    return cmds


def build_commonlib_python_cmds(ops, op_dict, run_mixops_pythontest):
    cmds = []
    kernelstest_path = os.path.abspath(f"{os.getcwd()}/tests/apitest/kernelstest")
    if not os.path.isdir(kernelstest_path):
        return cmds

    mix_path = os.path.join(kernelstest_path, "mix")
    for op in ops:
        if op not in op_dict:
            continue
        if run_mixops_pythontest and os.path.isdir(mix_path):
            for file in os.listdir(mix_path):
                if file.startswith("test_") and file.endswith(".py"):
                    op_name = file[len("test_") : -len(".py")]
                    op_name = op_name.split('.')[0].replace('_', '').lower()
                    if op in op_name:
                        cmd = ["python3", os.path.join(mix_path, file)]
                        cmds.append((cmd, f"commonlib pythontest for {op_dict[op]}", kernelstest_path))
        op_subdir = os.path.join(kernelstest_path, op_dict[op])
        if os.path.isdir(op_subdir):
            cmd = ["python3", "-m", "unittest", "discover", "-s", op_dict[op], "-p", "test*.py"]
            cmds.append((cmd, f"commonlib pythontest for {op_dict[op]}", kernelstest_path))
    return cmds


def _run_legacy_all_test():
    if is_aarch64():
        group1_cmds = build_legacy_smoke_test_cmds()
        group1_cmds.append(build_legacy_csvtest_all_cmd())
        group2_cmds = [build_legacy_pythontest_all_cmd(), build_legacy_torchatbtest_all_cmd()]
    else:
        group1_cmds = [build_legacy_csvtest_all_cmd(), build_legacy_torchatbtest_all_cmd()]
        group2_cmds = [build_legacy_pythontest_all_cmd()]
    run_legacy_two_groups(group1_cmds, group2_cmds)


def _need_build_testframework():
    set_env_sh = os.path.join(os.getcwd(), "output", "atb", "set_env.sh")
    if os.path.isfile(set_env_sh):
        logging.info(f"{set_env_sh} already exists, skip build testframework.")
        return False
    return True


def schedule_all_test(config):
    logging.info(
        "---------------------------------------- Starting Test: All Tests (Parallel) ----------------------------------------"
    )

    if _need_build_testframework():
        cmd = [
            "bash",
            f"{os.getcwd()}/scripts/build.sh",
            "testframework",
            "--no_werror",
            "--torch_atb",
            "--torch_atb_gcc_path=/usr/bin",
        ]
        if not run_test_cmd(cmd, test_mode="build for testframework"):
            return

    if not shell_source(f"{os.getcwd()}/output/atb/set_env.sh"):
        logging.error("source output/atb/set_env.sh failed!")
        exit(1)

    if not install_torch_atb():
        exit(1)

    if not USE_THREE_STREAM_SCHEDULER:
        _run_legacy_all_test()
        logging.info(
            "---------------------------------------- Run All Tests has completed! ----------------------------------------"
        )
        return

    profile = config["profile"]
    shard_index = config["shard_index"]
    shard_count = config["shard_count"]
    if shard_index < 0 or shard_index >= shard_count:
        raise ValueError(f"Invalid shard {shard_index}/{shard_count}")

    weights = _load_file_weights(profile)
    smoke_py_files = list_smoke_pytest_files() if is_aarch64() else []
    smoke_csv_files = list_smoke_csv_files() if is_aarch64() else []
    csv_files = list_csv_files()
    op_files = list_python_op_files()
    torch_dual, torch_single = build_torchatbtest_all_tasks()

    pool = []
    for kind, items in (
        ("smoke_py", smoke_py_files),
        ("smoke_csv", smoke_csv_files),
        ("csv", csv_files),
        ("python", op_files),
    ):
        for item in items:
            source = os.path.relpath(item[0], os.getcwd()).replace(os.sep, "/")
            pool.append((_file_weight(weights, kind, item), kind, item, source, item[2]))
    for dual, tasks in ((True, torch_dual), (False, torch_single)):
        for task in tasks:
            source_path = _torch_source_path(task)
            source = os.path.relpath(source_path, os.getcwd()).replace(os.sep, "/") if source_path else task[1]
            pool.append((weights.get(("torchatb", source), 15.0), "torchatb", task, source, dual))

    buckets, loads, shard_loads = _schedule_file_pool(pool, shard_count)
    lane_start, lane_end = _shard_lane_offsets(shard_count)[shard_index]
    local_buckets = buckets[lane_start:lane_end]
    local_loads = loads[lane_start:lane_end]
    logging.info("scheduler profile=%s shard=%d/%d files=%d", profile, shard_index, shard_count, len(pool))
    logging.info("estimated lane seconds: %s", [round(value) for value in loads])
    logging.info("estimated shard seconds: %s", [round(value) for value in shard_loads])

    opstest_root = f"{os.getcwd()}/tests/apitest/opstest"
    python_root = f"{opstest_root}/python"
    out_dir = f"{os.getcwd()}/output/atb/csvopstest"

    def _csv_shard_task(shard_dir, name):
        return (
            [
                "python3",
                f"{os.getcwd()}/tests/framework/python/CsvOpsTestTool/atb_csv_ops_test.py",
                "-i",
                shard_dir,
                "-o",
                out_dir,
                "-tt",
                "Function",
            ],
            f"csvtest for {name}",
        )

    def _ops_batch_task(items, name):
        operations_root = os.path.join(python_root, "operations")
        test_paths = sorted(os.path.relpath(path, operations_root).replace(os.sep, "/") for path, _ in items)
        return (
            ["python3", "-m", "unittest", *test_paths],
            f"pythontest for {name}",
            operations_root,
        )

    def _smoke_py_task(item):
        path, label, _ = item
        return (
            ["python3", "-m", "unittest", "discover", "-s", os.path.dirname(path), "-p", os.path.basename(path)],
            label,
        )

    def _build_stream_tasks(bucket, lane_index):
        csv_items = []
        smoke_csv_items = []
        python_items = []
        smoke_python_tasks = []
        torch_tasks = []
        for _, kind, item, _, _ in bucket:
            if kind == "csv":
                csv_items.append((item[0], item[1]))
            elif kind == "smoke_csv":
                smoke_csv_items.append((item[0], item[1]))
            elif kind == "python":
                python_items.append((item[0], item[1]))
            elif kind == "smoke_py":
                smoke_python_tasks.append(_smoke_py_task(item))
            else:
                torch_tasks.append(item)

        suffix = f"s{shard_index}_l{lane_index}"
        tasks = smoke_python_tasks
        if python_items:
            tasks.append(_ops_batch_task(python_items, f"operations_{suffix}"))
        if smoke_csv_items:
            dirs = _copy_files_to_shards(opstest_root, [f"smoke_csv_{suffix}"], smoke_csv_items)
            tasks.append(_csv_shard_task(dirs[0], f"smoke_csv_{suffix}"))
        high_memory_csv_items = [item for item in csv_items if os.path.basename(item[0]) == "paged_cache_load.csv"]
        regular_csv_items = [item for item in csv_items if os.path.basename(item[0]) != "paged_cache_load.csv"]
        if regular_csv_items:
            dirs = _copy_files_to_shards(opstest_root, [f"csv_{suffix}"], regular_csv_items)
            tasks.append(_csv_shard_task(dirs[0], f"csv_{suffix}"))
        tasks.extend(torch_tasks)
        for index, item in enumerate(high_memory_csv_items):
            name = f"high_memory_csv_{suffix}_{index}"
            dirs = _copy_files_to_shards(opstest_root, [name], [item])
            tasks.append(_csv_shard_task(dirs[0], name))
        return tasks

    os.environ["HCCL_HOST_SOCKET_PORT_RANGE"] = "auto"
    os.environ["HCCL_NPU_SOCKET_PORT_RANGE"] = "auto"
    os.environ["ATB_SHARE_MEMORY_NAME_SUFFIX"] = f"_atb_{profile}_s{shard_index}_{uuid.uuid4().hex[:12]}"
    streams = []
    manifest = {"profile": profile, "shard_index": shard_index, "shard_count": shard_count, "lanes": []}
    for lane_index, device in enumerate(SHARD_DEVICES[shard_index]):
        tasks = _build_stream_tasks(local_buckets[lane_index], lane_index)
        streams.append((tasks, device, f"s{shard_index}-{device}"))
        manifest["lanes"].append(
            {
                "devices": device,
                "estimated_seconds": round(local_loads[lane_index], 6),
                "files": [
                    {"kind": kind, "file": source, "weight_seconds": round(weight, 6), "dual": dual}
                    for weight, kind, _, source, dual in local_buckets[lane_index]
                ],
            }
        )

    os.makedirs(os.path.join(os.getcwd(), "output", "atb"), exist_ok=True)
    manifest_path = os.path.join(os.getcwd(), "output", "atb", f"ut_schedule_{profile}_shard_{shard_index}.json")
    with open(manifest_path, "w", encoding="utf-8") as target:
        json.dump(manifest, target, ensure_ascii=True, indent=2)
    logging.info("UT file schedule manifest: %s", manifest_path)

    run_n_groups(streams)
    logging.info(
        "---------------------------------------- Run All Tests has completed! ----------------------------------------"
    )


def schedule_precise_test(config):
    ops = config["ops"]
    op_dict = config["op_dict"]

    if _need_build_testframework():
        cmd = ["bash", f"{os.getcwd()}/scripts/build.sh", "testframework", "--no_werror"]
        if not run_test_cmd(cmd, test_mode="scripts/build.sh for testframework"):
            return

    if not shell_source(f"{os.getcwd()}/output/atb/set_env.sh"):
        logging.error("source output/atb/set_env.sh failed!")
        exit(1)

    logging.info(f"ATB_HOME_PATH: {os.environ.get('ATB_HOME_PATH')}")

    need_torch_atb = config["run_all_torch_atb_test"] or config["torch_atb_ops_to_test"]
    if need_torch_atb:
        install_torch_atb()

    group1_cmds = []
    group2_cmds = []

    group1_cmds.append((["bash", f"{os.getcwd()}/scripts/build.sh", "unittest", "--skip_build"], "unit-test"))

    if config["run_all_csvtest"]:
        group1_cmds.append(build_legacy_csvtest_all_cmd())
    elif ops:
        group1_cmds.extend(build_csvtest_ops_cmd(ops, op_dict))

    if config["run_all_torch_atb_test"]:
        group1_cmds.append(build_legacy_torchatbtest_all_cmd())
    elif config["torch_atb_ops_to_test"]:
        group1_cmds.extend(build_torchatbtest_ops_cmd(config["torch_atb_ops_to_test"]))

    if config["run_all_pythontest"]:
        group2_cmds.append(build_legacy_pythontest_all_cmd())
    elif ops:
        group2_cmds.extend(build_pythontest_ops_cmd(ops, op_dict))

    group2_cmds.extend(
        build_python_layers_cmds(config["diff_python_layers_test_files"], op_dict, config["run_mixops_pythontest"])
    )
    group2_cmds.extend(build_commonlib_python_cmds(ops, op_dict, config["run_mixops_pythontest"]))

    if group1_cmds and group2_cmds:
        run_legacy_two_groups(group1_cmds, group2_cmds)
    elif group1_cmds:
        rc, _ = run_group_serial(group1_cmds, SINGLE_GROUP_DEVICES)
        if not rc:
            exit(1)
    elif group2_cmds:
        rc, _ = run_group_serial(group2_cmds, SINGLE_GROUP_DEVICES)
        if not rc:
            exit(1)
    else:
        logging.info(
            "---------------------------------------- No test tasks to run ----------------------------------------"
        )

    if config["run_unit_test"]:
        if not ops:
            logging.info(
                "---------------------------------------- Starting Run-Common-lib-Unit-Test ----------------------------------------"
            )
            cmd = ["bash", f"{os.getcwd()}/scripts/build.sh", "kernelunittest", "--skip_build"]
            run_test_cmd(cmd, test_mode="scripts/build.sh for kernel-unit-test")
        else:
            logging.info(
                "---------------------------------------- Starting Run-Partial-Unit-Test ----------------------------------------"
            )
            torch_spec = importlib.util.find_spec("torch")
            torch_npu_spec = importlib.util.find_spec("torch_npu")
            ld_lib_path = os.environ.get('LD_LIBRARY_PATH')
            ld_lib_path = ":".join(
                (
                    torch_npu_spec.submodule_search_locations[0] + "/lib",
                    torch_spec.submodule_search_locations[0] + "/lib",
                    ld_lib_path,
                )
            )
            os.environ.update({'LD_LIBRARY_PATH': ld_lib_path})
            for op in ops:
                capitalized_op = capitalize_first_letter(op)
                filter_pattern = f"*{capitalized_op}*"
                print(f"--gtest_filter={filter_pattern}")
                atb_home = os.environ.get("ATB_HOME_PATH")
                if not atb_home:
                    logging.error("ATB_HOME_PATH is not set after sourcing set_env.sh")
                    exit(1)
                cmd = [f"{atb_home}/bin/kernels_unittest", f"--gtest_filter={filter_pattern}"]
                run_test_cmd(cmd, test_mode=f"kernels_unittest --gtest_filter={filter_pattern}")


def fn_gen_test_script(args):
    config = analyze_diff(args)
    config["profile"] = args.profile
    config["shard_index"] = args.shard_index
    config["shard_count"] = args.shard_count

    if config["no_need_run_test"]:
        logging.info(
            "---------------------------------------- No Need To Run Test ----------------------------------------"
        )
        exit(0)

    if config["run_all_test"]:
        shard_indexes = range(args.shard_count) if args.shard_index is None else (args.shard_index,)
        for shard_index in shard_indexes:
            shard_config = dict(config, shard_index=shard_index)
            schedule_all_test(shard_config)
    else:
        schedule_precise_test(config)

    logging.info("---------------------------------------- ALL DONE ! ----------------------------------------")
    exit(0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('-b', '--branch', default='master')
    parser.add_argument('--profile', choices=('910b', '310p'), default='910b')
    parser.add_argument('--shard-index', type=int)
    parser.add_argument('--shard-count', type=int, default=2)
    args = parser.parse_args()
    fn_gen_test_script(args)
