import os
import shutil

base_dir = os.path.abspath(".")
dist_target = os.path.join(base_dir, "dist", "AutoTestGUI")

copy_list = [
    ("config", "config"),
    ("canoe", "canoe"),
    ("captures", "captures"),
    ("testcases", "testcases"),
    ("utils", "utils"),
    ("i18n", "i18n"),
]

skip_dir_names = {
    "__pycache__",
    ".pytest_cache",
    "reports",
    "testlogs",
    ".git",
    ".vscode",
    "build",
    "dist",
}

def copy_filtered(src, dst):
    if not os.path.exists(src):
        print(f"[WARN] 源不存在，跳过：{src}")
        return
    if os.path.isdir(src):
        os.makedirs(dst, exist_ok=True)
        for entry in os.listdir(src):
            s_entry = os.path.join(src, entry)
            d_entry = os.path.join(dst, entry)
            if os.path.isdir(s_entry):
                if entry in skip_dir_names:
                    continue
                copy_filtered(s_entry, d_entry)
            else:
                shutil.copy2(s_entry, d_entry)
    else:
        shutil.copy2(src, dst)

# 复制目录列表
for src_rel, dst_rel in copy_list:
    s = os.path.join(base_dir, src_rel)
    d = os.path.join(dist_target, dst_rel)
    print(f"复制：{s} -> {d}")
    copy_filtered(s, d)

# 复制单独文件 conftest.py
src_conftest = os.path.join(base_dir, "conftest.py")
dst_conftest = os.path.join(dist_target, "conftest.py")
if os.path.exists(src_conftest):
    shutil.copy2(src_conftest, dst_conftest)
    print(f"复制：{src_conftest} -> {dst_conftest}")
else:
    print(f"[WARN] conftest.py 不存在，跳过")

print("\n资源复制完成！")
