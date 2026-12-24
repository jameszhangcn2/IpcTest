# report_generator.py
import os
from datetime import datetime


def generate_html_report(result_list, meta, out_path=None):
    if out_path is None:
        out_dir = "reports"
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(out_dir, f"test_report_{ts}.html")

    passed = sum(1 for r in result_list if r["status"] == "PASS")
    failed = len(result_list) - passed
    total = len(result_list)

    html = f"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>AutoTest 测试报告</title>
<style>
body {{font-family: "Microsoft Yahei", Arial, sans-serif; padding:20px; background:#f4f6f8;}}
.wrap {{max-width:1140px; margin:0 auto; background:#fff; padding:28px; border-radius:10px;box-shadow:0 1px 4px #00000015;}}
h2 {{color:#222; margin-top:0;}}
.info {{background:#edf4fc; padding:14px 16px; border-radius:6px; margin-bottom:18px;}}
.summary {{display:flex; gap:16px; margin:20px 0; flex-wrap:wrap;}}
.card {{padding:14px 20px; border-radius:8px; background:#f7f8fa; min-width:100px;text-align:center;}}
.card b {{font-size:22px;}}
.pass {{color:#00a846; font-weight:bold;}}
.fail {{color:#d92121; font-weight:bold;}}
table {{width:100%; border-collapse:collapse; margin-top:10px;}}
th,td {{border:1px solid #dcdfe6; padding:10px 12px; text-align:left;}}
th {{background:#eceef1;}}
</style>
</head>
<body>
<div class="wrap">
<h2>自动化测试报告</h2>
<div class="info">
<p><b>项目：</b>{meta.get("project","")}</p>
<p><b>开始时间：</b>{meta.get("start_time","")}</p>
<p><b>结束时间：</b>{meta.get("end_time","")}</p>
</div>
<div class="summary">
    <div class="card">总数<br><b>{total}</b></div>
    <div class="card pass">通过<br><b>{passed}</b></div>
    <div class="card fail">失败<br><b>{failed}</b></div>
</div>
<table>
<tr>
    <th>序号</th>
    <th>用例名称</th>
    <th>执行状态</th>
    <th>耗时(s)</th>
    <th>路径</th>
</tr>
"""
    for idx, row in enumerate(result_list, start=1):
        cls = "pass" if row["status"] == "PASS" else "fail"
        dur = row.get("duration",0)
        html += f"""
<tr>
    <td>{idx}</td>
    <td>{row.get('name','')}</td>
    <td class="{cls}">{row.get('status','')}</td>
    <td>{dur}</td>
    <td>{row.get('path','')}</td>
</tr>
"""
    html += """
</table>
</div>
</body>
</html>
"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path
