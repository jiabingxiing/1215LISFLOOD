# P23-06 强迫不确定性

- 状态：**blocked_data**

## 雨量

- 仅有 IMERG V07C 单源完整序列；ERA5 为另一源但为不同产品而非同一产品误差界；无独立雨量站资料对照。
- 已有：IMERG V07C、ERA5 两套不同产品（不是同一产品的误差界）。
- 不用两套产品的差异冒称观测误差；不生成情景。

## QVAR

- blocked_no_rating_curve_or_measurement_error
- 上游那堪 80703500 与左江龙州 80702200 只有流量列；无评级曲线/测验误差。
- 结论：不生成 QVAR 情景；边界流量仍作为固定强迫，其不确定性记为未见底。

## 已登记的口径

- 雨量：`net_rain.rain`（mm/h），SHA256 `6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341`。
- 时区：Asia/Shanghai; IMERG UTC→local; Excel naive→local；预热 48.0 h。
- 事件：{'n_lat': 6, 'n_lon': 9, 'lon_range': [106.894, 107.621], 'lat_range': [21.966, 22.461], 'full_aoi_total_mm': 247.1}
