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
import json
import logging
import os
import pathlib
import re
import shutil
import uuid

from atb_common import (
    deepseek_op_list,
    read_diff_file_list,
    run_test_cmd,
    shell_source,
    install_torch_atb,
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


DUAL_STREAM_DEVICES = "0,1"
SHARD_DEVICES = [(DUAL_STREAM_DEVICES, "2", "3"), ("0", "1", "2", "3")]
USE_THREE_STREAM_SCHEDULER = True


def analyze_diff(args):
    diff_file_list = read_diff_file_list(args)
    no_need_run_test = True

    for file in diff_file_list.splitlines():
        if re.search(r'\.md$', file):
            continue
        no_need_run_test = False
        break

    return {"no_need_run_test": no_need_run_test}


def build_legacy_csvtest_all_cmd():
    cmd = [
        "bash",
        f"{os.getcwd()}/scripts/build.sh",
        "csvopstest",
        "--skip_build",
        f"--csvopstest_options=-i {os.getcwd()}/tests/apitest/opstest/csv/ -o {os.getcwd()}/output/atb/csvopstest -tt Function",
    ]
    return (cmd, "all csvtest")


def build_legacy_pythontest_all_cmd():
    cmd = ["bash", f"{os.getcwd()}/scripts/build.sh", "pythontest", "--skip_build"]
    return (cmd, "all pythontest")


def build_legacy_torchatbtest_all_cmd():
    cmd = ["bash", f"{os.getcwd()}/scripts/build.sh", "torchatbtest", "--skip_build", "--torch_atb_gcc_path=/usr/bin"]
    return (cmd, "all torchatbtest")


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


def _copy_files_to_shards(root, shard_names, items):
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

    shard_indexes = range(args.shard_count) if args.shard_index is None else (args.shard_index,)
    for shard_index in shard_indexes:
        shard_config = dict(config, shard_index=shard_index)
        schedule_all_test(shard_config)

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
