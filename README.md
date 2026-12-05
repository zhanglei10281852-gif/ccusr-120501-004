# 便道积水观测接入

临时水尺用不同型号的探头和网关传到值班点。现场平板记录上岗和复测见证，通告岗位维护路段边界。

`fixtures/` 保存合成的现场记录和设备资料，`protocol.md` 说明字段与数据的单位。记录所用的时间起点均为各自场景的本地联调时钟。

运行环境为 Python 3.11。用 `python -m unittest discover -s tests -v` 检查资料和数据文件可读取，无须连接外部设备或服务。

泵和分流闸独立接点的现场联调入口见 `interlock.md`。路牌回单和水量证据见 `water-balance.md`。

## 联调程序

`integration/` 把资料读成可核验的结论，不连接外部设备：

```
python -m integration.demo          # 汇总全部联调结论
python -m integration observe      # 探头上岗、对时、标定与连续低水
python -m integration handoff       # 一段无线窗口内的串行排程
python -m integration permits       # 旧接续单、位置和实卸
python -m integration flow          # 双侧流量界与限流凭据
python -m integration survey        # 轮带覆盖与剖面复测
python -m integration yard          # 靠位、转运和实卸计数
python -m integration routes        # 候选路线与在途限制
```

被拒绝的选项会连同理由一起输出，例如：证据上界压线、间隔超窗、见证
不在段内、未知代次接续单、两端限流界不相交、轮带没有盖满。

柜体客户端在 `integration/panels.py`，对应 `device/legacy_interlocks.py`
的两个独立监听端口；`tests/test_panels.py` 会各自启动一个进程验证回包
丢失和重启重用顺序号的情形。
