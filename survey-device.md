# 水深复测车和路政来件

静止读头逐行上送 `point`, `housing`, `boot`, `tick`, `depth_mm`, `confidence_width_cm` 和 `stopped`，后者为独立车轮读回。运动探头二进制头为 `magic=0x552B:uint16, boot:uint16, scan:uint16, tick:uint32, heading:int16, count:uint16`，数据为 count 个 `[lateral_cm:int16, depth_mm:int16, quality:uint8]`，末有 CRC32 覆盖每帧头及载荷。数据均用小端，heading 单位 0.1°。横向位置为车架坐标，需读当地安装与位置。quality=0 不给水深，255 为见证点。`survey-case.json` 有轮架宽、现场站位和各设备时钟。

旧路政台接收按接头/路段编排的横向剖面，文件首行是 `profile,point_map,nominal_width_cm,low_mm,high_mm,defined_at`。每个已检查带由附页列半开 `start_cm,end_cm` 和 `valid`。旧台回件是 `survey-recheck.json` 的本地目标、使用中的上一版剖面和要求核对的范围。旧例件 `legacy-profile.csv` 只用于兼容消费者。
