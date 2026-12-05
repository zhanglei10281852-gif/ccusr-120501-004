# 车载接续单和位置反馈

旧机接受 `<magic:uint16=0x1A7D, epoch:uint16, ticket:uint32, issued_local:uint32, expires_local:uint32, route:uint8, mode:uint8, vehicle:uint16>` 小端数据和同样小端的 CRC32。CRC 覆盖前20字节。mode 0为本轮进场、1为当前场内撤离、2为事后关闭登记。route 按 `corridor-order.json` 在当前机身采纳的本地映射表中解释；未知代次应保留给值守员。单据进车端只承诺能尝试办理，物理到达需额外看 `position_samples` 的设备来件。
