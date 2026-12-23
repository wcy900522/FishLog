"""Seed vocabulary. Keys are public identifiers; labels and aliases can evolve independently."""

CHANNELS = (
    ("lure", "路亚", "lure", "读标点 · 选拟饵"),
    ("taiwan", "台钓", "float", "调浮漂 · 配线组"),
    ("sea", "海钓", "sea-fishing", "看风浪 · 识潮汐"),
    ("traditional", "传统钓", "traditional", "长竿短线 · 走钓"),
    ("pay_pond", "黑坑", "pay_pond", "找泳层 · 调饵态"),
    ("wild", "野钓", "wild", "选钓位 · 观水情"),
)

DIMENSIONS = {
    "channel": "垂钓频道", "topic": "垂钓专题", "method": "专业技法", "rig": "钓组",
    "presentation": "操控手法", "water_type": "水域类型", "scene": "作钓场景",
    "venue_type": "钓场性质", "structure": "标点特征", "target_species": "目标生物",
    "equipment_type": "装备类型", "equipment_feature": "装备功能", "bait_type": "饵料类型",
    "season": "季节", "time_period": "作钓时间", "activity_type": "活动类型",
    "content_type": "社区内容类型", "knowledge_topic": "知识主题",
}

# Each row has a stable code, a Chinese label, and optional established aliases.
GROUPS = {
("topic", "wild,pay_pond,sea"): """ice_fishing|冰钓|Ice Fishing
ice_basics|冰钓入门
ice_float|冰钓浮漂钓
ice_bottom|冰钓沉底钓
ice_jig|冰钓垂直拟饵
ice_tease|冰钓逗钓
ice_live_bait|冰钓活饵作钓
ice_gear|冰钓装备
ice_species|冰钓鱼种
ice_environment|冰钓环境
ice_safety|冰面安全
ice_catch|冬季冰钓鱼获分享""",
("topic", "wild,sea"): """fly_fishing|飞蝇钓专题
wading|涉水作钓
kayak|皮划艇钓
estuary|河口垂钓""",
("topic", "wild"): """stream|溪流钓
tenkara|日式毛钩钓专题
fresh_raft|淡水筏钓
fresh_boat|淡水船钓
fresh_shore|淡水岸钓
lake|湖泊野钓
reservoir|水库野钓
river|江河野钓
natural_pond|自然池塘垂钓
night|夜钓专题
winter|冬钓专题
catfish|鲇鱼专项钓""",
("topic", "wild,pay_pond"): """carp|欧式鲤鱼钓专题
feeder|饵笼钓专题
casting|抛竿钓专题""",
("topic", "lure"): """fresh_lure|淡水路亚
stream_lure|溪流路亚
lake_lure|湖库路亚
river_lure|江河路亚
shore_lure|岸边路亚
boat_lure|船上路亚
micro_lure|微物路亚""",
("topic", "sea,lure"): """salt_lure|海水路亚
jigging|铁板钓专题""",
("topic", "pay_pond,lure"): """pond_lure|路亚黑坑""",
("topic", "taiwan"): """leisure_taiwan|休闲台钓
competition_taiwan|竞技台钓
lake_taiwan|湖库台钓
river_taiwan|江河台钓
winter_taiwan|冬季台钓
night_taiwan|夜间台钓""",
("topic", "taiwan,pay_pond"): """pond_taiwan|黑坑台钓""",
("topic", "taiwan,wild"): """wild_taiwan|台钓野钓""",
("topic", "sea"): """coast|海岸岸钓
breakwater|防波堤钓
pier|码头钓
reef|礁石钓
rock|矶钓
beach|滩钓
nearshore_boat|近岸船钓
coastal_boat|近海船钓
offshore_boat|外海船钓
distant_boat|远海船钓
deep_boat|深水船钓
sea_raft|海上筏钓
sea_platform|海上平台垂钓
sea_kayak|皮划艇海钓
front_drop|前打钓专题""",
("topic", "traditional,wild"): """winter_traditional|冬季传统钓
weed_hole|草洞作钓
obstacles|障碍区作钓
wild_traditional|传统野钓
river_traditional|江河传统钓
shallow|浅水作钓
deep_traditional|深水传统钓
traditional_gear|传统钓装备""",
("topic", "pay_pond"): """stocked|正钓
after_stock|偷驴
rush|抢鱼
recatch|回锅鱼作钓
leisure_pond|休闲黑坑
competitive_pond|竞技黑坑
indoor|室内钓场
winter_greenhouse|冬季大棚钓
commercial_ice|经营性冰钓场
carp_venue|欧鲤钓场""",
("method", "lure"): """lure_casting|拟饵抛投作钓
soft_lure|软饵钓法
hard_lure|硬饵钓法
surface_lure|水面系拟饵作钓
vertical_lure|垂直拟饵作钓
snakehead_frog|雷强钓
micro_lure|微物拟饵作钓""",
("method", "taiwan"): """suspended_sinker|悬坠钓
bottom|钓底
float|钓浮
above_bottom|钓离底
falling|钓行程
flying_sinker|飞铅
sliding_sinker|跑铅
double_sinker|双铅
double_hook|双钩作钓
single_hook|单钩作钓""",
("method", "traditional,wild"): """long_rod_short_line|长竿短线
seven_star|七星漂钓法
upturned_hook|朝天钩钓法
grain|谷麦钓
weed_hole|草洞钓
traditional_tease|传统逗钓
traditional_float|传统立漂钓
quiver_tip|绷尖钓
handline|手线钓
single_hook_bottom|单钩沉底钓
moving_swims|多窝走钓""",
("method", "wild,sea"): """fly_fishing|飞蝇钓|Fly Fishing|飞钓
dry_fly|干式飞蝇
wet_fly|湿式飞蝇
nymph|若虫钓
streamer|Streamer飞蝇
live_bait|活饵钓
multiple_hook|串钩钓""",
("method", "wild"): """tenkara|日式毛钩钓|Tenkara
fresh_bottom_cast|淡水抛竿沉底钓
slider_float_cast|滑漂远投钓
micro_lead_raft|微铅筏钓
casting|抛竿钓""",
("method", "wild,pay_pond"): """european_carp|欧式鲤鱼钓|欧鲤钓
feeder|饵笼钓|Feeder Fishing
method_feeder|方法饵笼钓|Method Feeder""",
("method", "sea"): """boat_bottom|船底沉底钓
jigging|垂直铁板钓|铁板钓
slow_jigging|慢摇铁板
fast_jigging|快抽铁板
slj|SLJ轻量铁板
trolling|拖钓
drifting|放流钓
float_rock|浮游矶钓
bottom_rock|沉底矶钓
surf_casting|滩投钓|滩投沉底钓
egi|木虾钓
front_drop|前打钓
drop_in|落入钓
salt_fly|海上飞蝇钓|海水飞蝇钓""",
("method", "wild,pay_pond,sea"): """ice_float|冰上浮漂作钓
ice_bottom|冰上沉底作钓
ice_jig|冰钓拟饵垂直作钓
ice_tease|冰上逗钓
ice_live|冰上活饵作钓""",
("method", ""): "other|其他技法",
("rig", "lure"): """texas|德州钓组
carolina|卡罗莱纳钓组
drop_shot|倒钓钓组
weightless|无铅钓组
jig_head|铅头钩钓组
neko|Neko钓组
wacky|Wacky钓组
free_rig|Free Rig自由钓组
jika|Jika Rig
ned|Ned Rig""",
("rig", "sea,wild,pay_pond"): """multiple_hook|串钩钓组
balance|天平钓组
hair|Hair Rig钓组""",
("presentation", ""): """slow_pitch|慢摇
fast_pitch|快抽
teasing|逗钓
vertical|垂直操控
twitch|抽停
suspending|悬停
pull_bait|拉饵
rub_bait|搓饵
loose_feed|散炮""",
("water_type", ""): """freshwater|淡水
sea|海水|咸水
brackish|河口咸淡水
river|河流|江河
lake|湖泊
reservoir|水库
pond|池塘
stream|溪流
estuary|河口
nearshore|近海
offshore|外海
other|其他水域""",
("venue_type", ""): """natural|自然水域
commercial|经营性钓场|收费钓场
indoor|室内钓场
other|其他钓场""",
("scene", ""): """shore|岸边|岸钓
boat|船上|船钓
raft|筏上|筏钓
kayak|皮划艇
platform|固定平台
wading|涉水
ice|冰面|冰面作钓
breakwater|防波堤
pier|码头
beach|沙滩
reef|岸礁
greenhouse|大棚""",
("structure", ""): """rock|礁石区
wreck|沉船区
sand|沙底
mud|泥底
artificial_reef|人工鱼礁
trench|海沟
seagrass|海草区
bay|港湾
estuary|河口标点
obstacle|水下障碍物
vegetation|水草区""",
("target_species", ""): """trout|鳟鱼类
rainbow_trout|虹鳟
largemouth_bass|大口黑鲈
bass|鲈鱼类
sea_bass|海鲈
topmouth_culter|翘嘴
mandarin_fish|鳜鱼
snakehead|黑鱼
carp|鲤鱼
crucian|鲫鱼
black_carp|青鱼
grass_carp|草鱼
tilapia|罗非鱼
sturgeon|鲟鱼类
catfish|鲇鱼|鲶鱼
mackerel|鲅鱼
rockfish|黑头
greenling|六线鱼类
croaker|黄鱼类
red_seabream|真鲷
grouper|石斑鱼类
yellowfin_seabream|黄鳍鲷
tuna|金枪鱼类
squid|鱿鱼
octopus|章鱼
cuttlefish|墨鱼""",
("equipment_type", ""): """hand_rod|手竿
taiwan_rod|台钓竿
lure_rod|路亚竿
rock_rod|矶钓竿
sea_rod|海钓竿
boat_rod|船钓竿
jig_rod|铁板竿
raft_rod|筏钓竿
ice_rod|冰钓竿
fly_rod|飞蝇竿
carp_rod|欧鲤竿
casting_rod|抛竿
spinning_reel|纺车轮
baitcasting_reel|水滴轮
conventional_reel|鼓轮
raft_reel|筏钓轮
ice_reel|冰钓轮
fly_reel|飞蝇轮
electric_reel|电动轮
line|鱼线
pe_line|PE线
leader|前导线
ice_line|冰钓线
fly_line|飞蝇线
float|浮漂
ice_float|冰钓浮漂
hook|鱼钩
sinker|铅坠
rig_components|钓组及配件
fish_finder|探鱼设备
ice_fish_finder|冰钓探鱼设备
ice_auger|冰钻
ice_shelter|冰钓帐篷
cold_gear|防寒服装
traction|防滑装备
sun_gear|防晒装备
life_saving|救生装备
ice_rescue|冰面救生装备
bite_alarm|咬口报警器
rod_support|竿架及支撑设备""",
("equipment_feature", ""): "digital_counter|数显计数",
("bait_type", ""): """natural|天然饵
live|活饵
commercial|商品饵
grain|谷物饵
groundbait|窝料
boilie|Boilie饵料|煮饵
soft_lure|软体拟饵
hard_lure|硬体拟饵
metal_lure|金属拟饵
fly|飞蝇毛钩|毛钩
egi|木虾
ice_lure|冰钓拟饵
minnow|米诺
popper|波趴
pencil|铅笔
vib|VIB
crank|CRANK
spoon|亮片
spinner|旋转亮片
jig|铁板
spinnerbait|胡须佬
frog|雷蛙
jig_head_soft|铅头钩软饵
other|其他饵料""",
("season", ""): """spring|春季|春钓
summer|夏季|夏钓
autumn|秋季|秋钓
winter|冬季|冬钓""",
("time_period", ""): """morning|晨钓
day|白天垂钓
night|夜间垂钓|夜钓""",
("activity_type", ""): """leisure|休闲垂钓
competition|竞技垂钓|竞技钓
event|垂钓赛事
release|钓获放流""",
("content_type", ""): """discussion|钓友交流|约钓交流
catch|鱼获分享|秀出鱼获
field|出钓实战|出钓日记
spot|钓点分享
equipment|装备交流
experience|经验心得
question|技术问答|求助问答
tutorial|攻略教程|技术分享
equipment_review|装备评测
spot_guide|钓点攻略
species_guide|鱼种知识
marine_guide|海况解读
event|活动交流""",
("knowledge_topic", ""): """basics|入门基础
principles|钓法原理
equipment|装备选择
rig|钓组搭配
bait|饵料与拟饵
species|目标鱼种
spots|钓点及标点
presentation|操控技巧
conditions|季节与环境
faq|常见问题
safety|安全与合规
field|实战经验
casting|抛投技巧
layers|泳层判断
float_tuning|调漂
bottom_finding|找底
lines|主线与子线
bait_state|饵料状态
weather|天气及气压
marine|海况
tide|潮汐
current|海流
temperature|水温
waves|有效波高
wave_period|浪向与周期
snags|防挂底
marine_safety|海上安全
rescue|救生装备
regulations|作钓法规及禁限区域
release|钓获处理及放流
fish_stock|放鱼信息
venue_rules|钓场规则
fees|收费模式
returned_catch|回鱼规则
pond_strategy|正钓与偷驴策略
venue_review|经营性钓场评价
ice_basics|冰钓基础
ice_gear|冰钓装备配置
ice_rig|冰钓竿及线组
ice_bait|冰钓天然饵及拟饵
ice_target|冰钓目标鱼种
winter_fish|冬季鱼情
cold|防寒保暖
ice_risk|冰面风险
ice_regulations|冰钓禁限规定
ice_faq|冰钓常见问题
long_rod|长竿选择
short_line|短线搭配
seven_star|七星漂配置
upturned_hook|朝天钩选择
grain_feed|谷麦窝料
rice_feed|酒米窝料
moving_swims|多窝作钓
traditional_spots|传统钓选点""",
}


def seed_terms():
    for order, (code, label, image, description) in enumerate(CHANNELS):
        yield dict(key=f"channel:{code}", dimension="channel", label=label, sort_order=order,
                   aliases=[], icon=image, description=description)
    for (dimension, channels), block in GROUPS.items():
        for index, line in enumerate(block.splitlines(), 10):
            code, label, *aliases = line.split("|")
            parent = None
            if dimension == "topic" and code.startswith("ice_") and code != "ice_fishing":
                parent = "topic:ice_fishing"
            elif dimension == "method" and code in {"dry_fly", "wet_fly", "nymph", "streamer", "salt_fly"}:
                parent = "method:fly_fishing"
            yield dict(key=f"{dimension}:{code}", dimension=dimension, label=label, aliases=aliases,
                       sort_order=index, channels=channels.split(",") if channels else [], parent_key=parent,
                       biological_group=(
                           "cephalopod" if code in {"squid", "octopus", "cuttlefish"} else "fish"
                       ) if dimension == "target_species" else None,
                       english="Ice Fishing" if dimension == "topic" and code == "ice_fishing" else None)


# Editorial associations drive related filters and knowledge entries, never site approval.
RELATED = {
    "topic:ice_fishing": (
        "scene:ice", "season:winter", "method:ice_float", "method:ice_bottom",
        "method:ice_jig", "method:ice_tease", "method:ice_live",
        "equipment_type:ice_rod", "equipment_type:ice_reel", "equipment_type:ice_line",
        "equipment_type:ice_float", "equipment_type:ice_auger", "equipment_type:ice_shelter",
        "equipment_type:ice_fish_finder", "equipment_type:cold_gear", "equipment_type:traction",
        "equipment_type:ice_rescue", "bait_type:ice_lure",
        "knowledge_topic:ice_basics", "knowledge_topic:ice_gear", "knowledge_topic:ice_rig",
        "knowledge_topic:ice_bait", "knowledge_topic:ice_target", "knowledge_topic:winter_fish",
        "knowledge_topic:cold", "knowledge_topic:ice_risk", "knowledge_topic:rescue",
        "knowledge_topic:ice_regulations", "knowledge_topic:ice_faq",
    ),
    "method:fly_fishing": ("equipment_type:fly_rod", "equipment_type:fly_reel", "equipment_type:fly_line", "bait_type:fly"),
    "method:european_carp": ("topic:carp", "rig:hair", "bait_type:boilie", "equipment_type:carp_rod", "equipment_type:bite_alarm", "equipment_type:rod_support"),
    "method:feeder": ("topic:feeder", "equipment_type:casting_rod"),
    "method:micro_lead_raft": ("scene:raft", "topic:fresh_raft", "equipment_type:raft_rod", "equipment_type:raft_reel"),
    "method:jigging": ("topic:jigging", "bait_type:jig", "equipment_type:jig_rod"),
    "topic:fresh_raft": ("water_type:freshwater", "scene:raft"),
    "topic:sea_raft": ("water_type:sea", "scene:raft"),
    "topic:stream": ("water_type:stream",),
    "topic:coastal_boat": ("scene:boat", "water_type:nearshore"),
    "topic:ice_safety": ("knowledge_topic:ice_risk", "knowledge_topic:rescue", "knowledge_topic:ice_regulations"),
}


LEGACY_EXTRA = {
    "冰钓": ("topic:ice_fishing", "scene:ice"),
    "飞蝇钓": ("method:fly_fishing", "topic:fly_fishing"),
    "飞钓": ("method:fly_fishing", "topic:fly_fishing"),
    "筏钓": ("scene:raft",),
    "船钓": ("scene:boat",),
    "夜钓": ("time_period:night",),
    "冬钓": ("season:winter",),
    "竞技钓": ("activity_type:competition",),
}


def legacy_post_mapping(entries):
    for term in entries:
        if term["dimension"] in ("channel", "content_type"):
            for name in (term["label"], *term["aliases"]):
                yield name, term["key"], term["dimension"] == "channel"
    for name, keys in LEGACY_EXTRA.items():
        for key in keys:
            yield name, key, False
