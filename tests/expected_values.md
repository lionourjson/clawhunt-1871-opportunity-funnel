# #1871 手工计算表（虚构数据集 org-demo / site-east，period=2026-10）

数据集定义见 tests/conftest.py `seed_demo_site`（14 条有效商机 + 2 条排除项 + 1 条他站商机）。
period_start=2026-10-01T00:00:00Z，period_end_exclusive=2026-11-01T00:00:00Z。

## 期末时点快照（DASH_OPP_FUNNEL_STAGES，验收 1 前半）

商机在 2026-10-31T23:59:59Z 所处阶段：

| 商机 | 阶段@期末 | staff | demand_type | origin |
|---|---|---|---|---|
| o1 云帆智造 | closed_won | staff-1 | supply_chain | workbench |
| o2 东湖新材料 | closed_won | staff-2 | tech_coop | mini_program |
| o3 南屿数字 | closed_won | staff-1 | venue | ops_import |
| o4 临江生物 | closed_lost | staff-3 | supply_chain | referral |
| o5 青梧设计 | closed_lost | staff-2 | talent | workbench |
| o6 白鹭物流 | closed_lost | staff-1 | venue | ops_import |
| o7 栖霞农业 | reviewing | staff-2 | tech_coop | mini_program |
| o8 松岭能源 | staff_followup | staff-3 | supply_chain | workbench |
| o9 云杉检测 | offline_docking | staff-1 | talent | referral |
| o10 汀兰文化 | posted | 未分配 | venue | ops_import |
| o11 榕城会展 | reviewing | 未分配 | tech_coop | workbench |
| o12 南风咨询 | offline_docking | staff-2 | supply_chain | mini_program |
| o13 凌云门窗 | posted | staff-3 | talent | referral |
| o14 竹里茶室 | closed_won | staff-1 | venue | workbench |
| o15 已删除测试商 | （软删除，排除） | — | — | — |
| o16 十一月新商 | （11-03 发布，期外，排除） | — | — | — |

五阶段快照计数：**posted=2（o10,o13）、reviewing=2（o7,o11）、staff_followup=1（o8）、
offline_docking=2（o9,o12）、closed_won=4（o1,o2,o3,o14）**；closed_lost=3（o4,o5,o6，不在五阶段内）。

## 相邻阶段转化率（DASH_OPP_FUNNEL_CONVERSION，期内进入口径）

期内（10 月）进入各阶段的事件数（排除软删除的 o15 与期外商机）：

- 进入 posted：o3,o4,o6,o7,o8,o9,o10,o11,o12,o13,o14 = **11**
- 进入 reviewing：o3,o4,o6,o7,o8,o9,o11,o12,o14 = **9**
- 进入 staff_followup：o3,o4,o6,o8,o9,o12,o14 = **7**
- 进入 offline_docking：o5(10-10),o6(10-15),o3(10-18),o4(10-20),o9(10-22),o12(10-24),o14(10-26) = **7**
- 进入 closed_won：o2(10-05),o3(10-28),o14(10-30) = **3**

转化率（4 位小数）：posted→reviewing = 9/11 = **0.8182**；reviewing→staff_followup = 7/9 =
**0.7778**；staff_followup→offline_docking = 7/7 = **1.0**；offline_docking→closed_won = 3/7 = **0.4286**。

## 各阶段平均停留时长（DASH_OPP_STAGE_AVG_STAY，期内离开的停留事件）

- posted 离开（9 件）：o3,o4,o6,o8,o9,o11,o12,o14 各 1 天 + o7 2 天 = 10 天 / 9 = **96,000 秒**
- reviewing 离开（7 件）：o3 5d, o4 3d, o6 1d, o8 5d, o9 3d, o12 2d, o14 2d = 21 天 / 7 = **259,200 秒**
- staff_followup 离开（7 件）：o3 10d, o4 11d, o5 09-20→10-10 20d, o6 3d, o9 6d, o12 6d, o14 5d
  = 61 天 / 7 = 5,270,400 秒 → **752,914 秒**
- offline_docking 离开（6 件）：o2 09-25→10-05 10d, o3 10d, o4 6d, o5 10-10→10-14 4d, o6 4d, o14 4d
  = 38 天 / 6 = 3,283,200 秒 → **547,200 秒**
- closed_won：无离开事件（终止阶段）→ **null**（completed_events=0）

## 匹配接受率（DASH_MATCH_ACCEPTANCE_RATE）

期内 responded 的匹配：o3 2 accepted；o2 1 rejected；o4 1 rejected；o8 1 accepted；
o14 2 accepted + 1 rejected。pending（o9, o7）不参与；o1 的 9 月响应不算期；o15 软删除不算。
accepted=5，rejected=3，responded=8，rate = 5/8 = **0.625**。

## 需求响应时长中位数（DASH_OPP_RESPONSE_TIME_MEDIAN）

期内 first_response 的商机：o3,o4,o6,o8,o9,o11,o12,o14 各 1 天（86,400 秒），o7 2 天
（172,800 秒）→ 9 个样本，中位数 = **86,400 秒**（sample_size=9）。
无响应的 o10、o13 不参与；o15 软删除不参与。

## 丢单原因分布（DASH_OPP_LOST_REASONS）

期内进入 closed_lost：o4 price、o5 no_match、o6 budget → 按计数降序、同数按键升序：
**budget=1, no_match=1, price=1**，lost_total=**3**。

## 近 12 周趋势（周一为周起点，已用 Python 日历核对 2026-10-31 为周六）

12 周：2026-08-10, 08-17, 08-24, 08-31, 09-07, 09-14, 09-21, 09-28, 10-05, 10-12, 10-19, 10-26。

posted（发布时间落周）：
- 08-10:1（o1）、08-17:0、08-24:0、08-31:1（o2）、09-07:0、09-14:1（o5）、09-21:0、
- 09-28:1（o3）、10-05:3（o4,o6,o8）、10-12:3（o9,o12,o14）、10-19:2（o7,o10）、10-26:2（o11,o13）

closed_won（进入成交阶段时间落周）：
- 08-10:0 … 09-14:1（o1 09-20）、09-21:0、09-28:0、10-05:1（o2）、10-12:0、10-19:0、10-26:2（o3,o14）

## 有效连接数（DASH_MATCH_ACTIVE_CONNECTIONS，stub 桩表口径）

期末时点 active 的连接：云帆智造–东湖新材料（08-01 起）、南屿数字–临江生物（09-15 起）、
松岭能源–云杉检测（10-20 起）= **3**；青梧设计–白鹭物流 10-15 已断开、汀兰文化–榕城会展
11-05 才连接 → 不计。**成交数 4 单独返回，不与有效连接 3 混同。**

## 拆分维度分组（验收 3：每组之和 = 未分组总数）

staff：staff-1{posted0,reviewing0,followup0,offline1,won3}、staff-2{0,1,0,1,1}、
staff-3{1,0,1,0,0}、unassigned{1,1,0,0,0} → 各阶段和 2/2/1/2/4 ✓，closed_lost 和 = 1+1+1+0 = 3 ✓

demand_type：supply_chain{0,0,1,1,1}、tech_coop{0,2,0,0,1}、venue{1,0,0,0,2}、talent{1,0,0,1,0}
→ 和 2/2/1/2/4 ✓，closed_lost 和 = 3 ✓

origin：workbench{0,1,1,0,2}、mini_program{0,1,0,1,1}、ops_import{1,0,0,0,1}、referral{1,0,0,1,0}
→ 和 2/2/1/2/4 ✓，closed_lost 和 = 3 ✓
