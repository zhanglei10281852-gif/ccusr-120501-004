# 入渠和排渠累计量

`inflow-meter.bin` 是现场累计量，记录小端 `<device:uint8,boot:uint8,tick:uint32,counter:uint16,range_id:uint8,flags:uint8>` 和小端 CRC32，flags 位0 表示超量程，位1 表示设备声明本时段反流。counter 单位为规定量程中的 0.1 L，16 位回卷。`flow-calibration.json` 记录该时点物理连接、读数范围和相同断面面积。液位和水量分别给自己的事件时间来源；完整通过所需时间另从实车回报确定。阶梯高度关系只在已有本次水位校准允许的范围内比较。

旧水利台接受 `reach,at_ms,lower_l,upper_l,covered_only,route_revision`；未知范围留空，旧台保留真实实测边和门位回执。历史样本是 `legacy-hydraulic.csv`。独立复测 `balance-followup.json` 只用于晚班后局部路线复测，附真实接头回读、两个拥有不同实际采用门位的设备以及局部重新申请。

末班接管先有 `locked-flow-offers.ndjson` 中两端固有限流装置的真实采用与有效期限。它们在各自收到后给出可安全依赖的带锁物理界，任一端超限由独立触点通知，不能预先宣称此次运行已实测。通行承诺须结合最早有效结束、起算水位和完整作业时长。

两只独立流量计实际接在 I2/O2。 `safe-bypass-intervals.ndjson` 的起止边界各自含时钟误差，所报流量上下界覆盖该条边界之间可确定的整个测量段，量纲均为 L/s。旧 O1 后收到的流量仍只适用于旧管渠。沿段观测起算至通行、停车及卸载后须保留各段实际覆盖；边界重叠可接续，缺一端则当段没有双侧净流量证据。累积实测文件到 67022 才回到值班台，不能用它说明早班曾占有未来观测。早期锁定依据和末尾实测所支持的期间可能不同。

`junction-feedback.ndjson` 从闸、泵、现场路牌与车仓分别采集。路牌有分路段的本机图版，兼容端 `python compat/switchyard_import.py fixtures/reopen-terminal.sqlite3 fixtures/locked-flow-offers.ndjson fixtures/safe-bypass-intervals.ndjson` 读取已采用、拒收和后验实程记录。修正单指向确实在本机拒收的原本及当时双侧可用的限流凭据摘要；后验收到原始实测后附到原程。邻段可仍在原地图库。新图送达、正式采用、阀门确实切到实际低流量和路牌开闸必须分别可查。
