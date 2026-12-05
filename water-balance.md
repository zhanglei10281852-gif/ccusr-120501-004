# 入渠和排渠累计量

`inflow-meter.bin` 是现场累计量，记录小端 `<device:uint8,boot:uint8,tick:uint32,counter:uint16,range_id:uint8,flags:uint8>` 和小端 CRC32，flags 位0 表示超量程，位1 表示设备声明本时段反流。counter 单位为规定量程中的 0.1 L，16 位回卷。`flow-calibration.json` 记录该时点物理连接、读数范围和相同断面面积。液位和水量分别给自己的事件时间来源；完整通过所需时间另从实车回报确定。阶梯高度关系只在已有本次水位校准允许的范围内比较。

旧水利台接受 `reach,at_ms,lower_l,upper_l,covered_only,route_revision`；未知范围留空，旧台保留真实实测边和门位回执。历史样本是 `legacy-hydraulic.csv`。独立复测 `balance-followup.json` 只用于晚班后局部路线复测，附真实接头回读、两个拥有不同实际采用门位的设备以及局部重新申请。
