# P24R1 SWOT WSE 垂向基准说明

- WSE 参考：WGS84 ellipsoid height (NASA product page & granule metadata)
- 矛盾：Granule SHP XML field description says WSE is 'with respect to the geoid', while the NASA PO.DAAC product page says WGS84 ellipsoid. Both cited; unresolved.
- Granule geoid 字段：geoid_hght (EGM2008-derived, per SHP XML)
- 规则：No absolute DEM−WSE difference is computed while the DEM vertical datum is unknown. Orthometric conversion H=h−N is only a sensitivity column. Longitudinal slope uses same-pass ellipsoid WSE differences; geoid variation over 27 km is not assumed constant.
- geoid 变化：Ming River geoid_hght varies per pass by up to ~3.2 m within the study area.
- Ming River geoid_hght 实测范围：-999999999999.00 … -22.90 m（按 pass 统计：062_AS: -999999999999.00..-23.96; 271_AS: -999999999999.00..-22.90; 340_AS: -999999999999.00..-22.91; 577_AS: -999999999999.00..-23.58）

**禁止**：在 DEM 垂向基准未闭合前输出绝对 DEM−WSE 差；不得默认 27 km 内大地水准面为常数。正高转换 H=h−N 仅作为敏感性列，不作为验证数据。

