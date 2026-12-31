# tools/cznlib

## log_to_csv.py

把 `cznlib.benchmark` 诊断快照日志转成 CSV。真实快照只在显式调用 `CznDebug.DumpResourceSnapshot()`（设置页按钮/测试钩子）时输出一行 `event=snapshot`，由 ` | ` 连接所有提供方，不含角色/UG/UX/会话上下文，也不会凭日志文件名猜测。

```powershell
# 旧命令保持兼容
python tools/cznlib/log_to_csv.py --log <input.log> --out tmp/out.csv

# 真实无上下文快照：用本地元数据文件补充上下文
python tools/cznlib/log_to_csv.py --log <input.log> --out tmp/out.csv --context tmp/run_context.json

# 或直接用命令行参数
python tools/cznlib/log_to_csv.py --log <input.log> --out tmp/out.csv `
  --session s1 --character meilin --ugux ug --warmup on --spine-batch on --benchmark on
```

元数据 JSON 示例：

```json
{
  "default":  {"warmup": "on", "spine_batch": "on", "benchmark": "on"},
  "sessions": {"s1": {"character": "meilin", "ugux": "ug"},
               "s2": {"character": "yuki", "ugux": "ux"}}
}
```

规则：

- 上下文来源优先级：cznlib 自身日志行 > 命令行参数 > 元数据 `sessions.<会话>` > 元数据 `default`。
- 只接受 cznlib 行（`mod=cznlib`、`event=benchmark.context`、`cznlib.benchmark:` 或 `CZNLIB_*`）；其他 Mod 或无关角色行忽略。
- 日志出现新 `session` 时丢弃上一会话的日志上下文，不跨会话沿用角色；会话对应角色由元数据 `sessions` 显式提供。
- 两个非空来源对同一字段取值不一致时，该行无效并标注 `context_conflict:<字段>`，保留高优先级值。
- 缺字段、零帧、首次演出为 0、关闭采集、nan/inf、负值、缺上下文均标 `valid=0` 并写明 `invalid_reason`；原始值原样保留，不填 0、不当作收益。

自测：`python tools/cznlib/test_log_to_csv.py`
