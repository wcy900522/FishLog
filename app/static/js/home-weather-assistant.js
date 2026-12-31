/* Homepage copy and formatting for the server's weather rules. */
(() => {
 'use strict';
 const $ = id => document.getElementById(id);
 const set = (id, value) => {
  const el = $(id);
  if (el && el.textContent !== value) el.textContent = value;
 };
 const number = value => typeof value === 'number' && Number.isFinite(value);
 const value = (v, unit = '', digits = 0) => number(v) ? v.toFixed(digits) + unit : '暂无';
 const states = {good: '适宜出钓', caution: '谨慎出钓', avoid: '不建议出钓', unknown: '暂无法评估'};
 const reasons = {
  calm: ['核心气象指标未触发风险阈值', '当前风速、阵风与降水指标未触发风险阈值，请同时查看当地预警。'],
  forecast_partial: ['后续预报不完整', '当前核心数据可用于判断，部分后续时段尚缺风雨信息，请留意预报更新。'],
  time_unknown: ['数据时间待确认', '当前核心数据可读，请同时核对预报时间。'],
  incomplete: ['核心天气数据暂缺', '当前气象或未来时段的关键指标不全，无法完成评估。'],
  expired: ['天气数据已过期', '模型时段或缓存已超出评估有效期，请以最新预报和当地预警为准。'],
  failed: ['天气更新失败', '更新失败，缓存仅供参考，请查询最新预报和当地预警。'],
  thunder: ['雷暴风险', '有雷暴风险，请避开水边。听到雷声立即进入坚固建筑或硬顶车辆。'],
  thunder_hail: ['雷暴伴冰雹风险', '有雷暴伴冰雹风险，请避开水边并进入坚固建筑或硬顶车辆。'],
  ice: ['冻雨或雨凇风险', '冻雨或冻结性毛毛雨可能导致岸边和道路结冰打滑。'],
  heavy_rain: ['强降雨', '预报有强降雨，请远离可能快速涨水的河道和低洼岸边。'],
  heavy_precipitation: ['短时降水偏强', '模型单小时降水量触发强降水提示，请避开低洼岸边。'],
  heavy_snow: ['强降雪', '预报有强降雪，岸边可能积雪打滑，视线也可能受限。'],
  strong_wind: ['强风', '持续风速触发强风阈值，请避开开阔岸段。'],
  strong_gusts: ['强阵风', '阵风触发强风阈值，开阔岸段阵风可能影响站立和控竿。'],
  very_low_visibility: ['能见度很低', '预报能见度很低，请延后前往陌生岸段。'],
  extreme_cold: ['严寒', '温度或体感触发严寒阈值，请减少低温暴露。'],
  extreme_heat: ['酷热', '温度或体感触发酷热阈值，请避开高温时段。'],
  wind: ['风速偏大', '岸边风速偏大，留意抛竿和站位。'],
  gusts: ['阵风明显', '阵风偏强，备好防风衣物并留意现场风力。'],
  low_visibility: ['能见度偏低', '雾或低能见度可能影响辨路和观察岸边。'],
  wet: ['有降水信号', '当前天气或未来预报有降水信号，注意防水和湿滑路面。'],
  substantial_rain: ['降水量偏大', '部分时段单小时预计降水量偏大，建议留意水位变化。'],
  cold: ['气温或体感偏低', '气温或体感偏低，注意末端保暖。'],
  heat: ['气温或体感偏高', '气温或体感偏高，宜补水并减少高温时段活动。'],
  uv: ['紫外线较强', '有较强紫外线时段，长时间在水边应加强遮阳和防晒。'],
  pressure_change: ['气压变化明显', '预计3小时气压变化较明显，可结合其他预报关注天气变化。'],
 };
 const kinds = {drizzle: '毛毛雨', rain: '雨', showers: '阵雨', snow: '降雪', sleet: '雨夹雪', freezing_rain: '冻雨', thunder: '雷雨', hail: '雷雨伴冰雹'};
 const levels = {low: '低', moderate: '中等', high: '高', very_high: '很高', extreme: '极高'};
 const pressureTypes = {msl: '海平面气压', surface: '地面气压'};
 const directions = {up: '上升', down: '下降', steady: '相对平稳'};
 const outfits = {
  freezing: ['多层保暖、防风外套、帽子、手套', '穿多层保暖衣和防风外套，戴帽子和手套，减少长时间户外暴露。'],
  cold: ['保暖内衣、抓绒、防风保暖外套', '保暖内衣搭配抓绒，外层选羽绒服或防风保暖外套。'],
  cool: ['保暖内层、抓绒、防风冲锋衣', '穿保暖内层和抓绒，外搭防风冲锋衣。'],
  mild: ['长袖、薄抓绒、轻型防风外套', '长袖叠穿薄抓绒，备轻型防风外套。'],
  warm: ['透气速干衣、防晒服', '穿透气速干衣和防晒服。'],
  hot: ['轻薄速干衣、防晒服、遮阳帽', '穿轻薄速干衣和防晒服，加遮阳帽。'],
  very_hot: ['透气防晒装备、补水、避开高温', '穿透气防晒装备，及时补水并减少高温时段活动。'],
 };
 const outfitExtras = {
  wind: ['注意防风', '阵风或风速偏大，扣紧帽子、拉好防风外层。'],
  wet: ['防水防滑', '备防水外层和防滑鞋，留意湿滑岸边。'],
  cold: ['带帽子手套', '加帽子、手套和保暖鞋。'],
  heat: ['补水遮阳', '随身带水，尽量在阴凉处休息。'],
  uv: ['加防晒装备', '加防晒服、遮阳帽或防紫外线眼镜。'],
 };
 const sunCopy = {
  unknown: ['紫外线暂无 · 水边久待请遮阳', '当前和近期紫外线数据暂缺。水边久待可使用防晒服、遮阳帽和广谱防晒霜。'],
  low: ['水边久待备遮阳帽与防晒服', '水边长时间活动仍可带遮阳帽、防晒服和防紫外线眼镜，留意水面反光。'],
  moderate: ['防晒服、遮阳帽、广谱 SPF30+', '穿防晒服，戴遮阳帽和防紫外线眼镜，裸露皮肤涂广谱 SPF30+ 防晒霜。'],
  high: ['防晒服、帽子、护目镜、SPF30+', '穿防晒服，戴遮阳帽、防紫外线眼镜和防晒面罩，裸露皮肤涂广谱 SPF30+ 防晒霜。留意水面反光。'],
  very_high: ['加强遮阳，避开正午强紫外线', '尽量避开正午强紫外线时段。穿防晒服，戴遮阳帽、防紫外线眼镜和防晒面罩，使用广谱 SPF30+ 防晒霜。'],
 };

 function zoneFor(data) {
  const zone = data.assistant?.timezone || (data.source === 'met-norway' ? 'Asia/Shanghai' : data.timezone) || 'UTC';
  try { return new Intl.DateTimeFormat('zh-CN', {timeZone:zone}).resolvedOptions().timeZone; }
  catch (error) { if (!(error instanceof RangeError)) throw error; return 'UTC'; }
 }

 function clock(zone, now) {
  const format = options => new Intl.DateTimeFormat('zh-CN', {timeZone: zone, ...options});
  const hour = format({hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});
  const date = format({year: 'numeric', month: 'numeric', day: 'numeric'});
  const offset = format({timeZoneName: 'shortOffset'});
  const day = stamp => {
   const parts = Object.fromEntries(date.formatToParts(stamp * 1000).map(part => [part.type, part.value]));
   return Date.UTC(parts.year, parts.month - 1, parts.day);
  };
  const hourText = stamp => hour.format(stamp * 1000);
  const label = (stamp, reference = now) => {
   const difference = (day(stamp) - day(reference)) / 86400000;
   const prefix = difference === 0 ? '' : difference === 1 ? '次日 ' : date.format(stamp * 1000) + ' ';
   return prefix + hourText(stamp);
  };
  const offsetAt = stamp => offset.formatToParts(stamp * 1000).find(part => part.type === 'timeZoneName')?.value;
  return {hour: hourText, label, span(start, end) {
   const change = offsetAt(start) !== offsetAt(end);
   return label(start) + (change ? ' ' + offsetAt(start) : '') + '–'
    + label(end, start) + (change ? ' ' + offsetAt(end) : '');
  }};
 }

 function metric(id, v, unit, digits = 0) {
  const el = $(id);
  if (!el) return;
  el.classList.toggle('is-missing', !number(v));
  el.replaceChildren(document.createTextNode(number(v) ? v.toFixed(digits) : '暂无'));
  if (!number(v)) return;
  const suffix = document.createElement('span');
  suffix.className = 'weather-assistant__unit';
  suffix.textContent = unit;
  el.append(' ', suffix);
 }

 function list(id, rows) {
  const el = $(id);
  if (!el) return;
  el.replaceChildren(...rows.map(row => {
   const li = document.createElement('li');
   li.textContent = row;
   return li;
  }));
  el.hidden = !rows.length;
 }

 function gustHint(gust, wind) {
  const g = number(gust) ? gust : wind;
  if (!number(g)) return '';
  if (g < 12) return '微风易观漂';
  if (g < 24) return '和风留意抛投';
  if (g < 38) return '阵风偏强慎用长竿';
  return '强阵风避开陡岸';
 }

 function humidityHint(h) {
  if (!number(h)) return '';
  if (h < 35) return '空气偏干';
  if (h <= 72) return '湿度适中';
  if (h <= 86) return '空气湿润';
  return '高湿留意闷热';
 }

 function visibilityHint(visKm, atLabel) {
  if (!number(visKm)) return '';
  const state = visKm < 1 ? '浓雾低视距' : visKm < 5 ? '轻雾留意岸边' : visKm < 10 ? '视距良好' : '视野开阔';
  return atLabel && visKm < 10 ? state + ' · ' + atLabel : state;
 }

 function rainText(window, local) {
  const kind = window.types.map(type => kinds[type]).filter(Boolean).join('、') || '降水';
  const probability = number(window.max_probability) ? ' · 最高单小时概率 ' + window.max_probability + '%' : '';
  return local.span(window.start, window.end) + ' ' + kind + '可能' + probability;
 }

 function renderRain(rain, local) {
  const windows = rain?.intervals ?? [];
  let summary = rain ? (rain.incomplete ? '部分时段预报缺失' : '暂无明显降水信号') : '暂无预报';
  if (windows.length === 1) summary = (rain.continuous ? '持续降水 · ' : '') + rainText(windows[0], local);
  if (windows.length > 1) summary = '';
  set('environmentRain', summary);
  list('environmentRainIntervals', windows.length > 1 ? windows.map(row => rainText(row, local)) : []);
  set('environmentRainCoverage', rain?.incomplete && windows.length ? '部分时段预报缺失' : '');
  if ($('environmentRainCoverage')) $('environmentRainCoverage').hidden = !rain?.incomplete || !windows.length;
  if ($('environmentRainDetail')) $('environmentRainDetail').hidden = !windows.length;
  list('environmentRainDetailList', windows.map(row => {
   const total = number(row.total_mm) ? ' · 预计累计 ' + row.total_mm + ' mm' : ' · 累计量暂无';
   const probability = number(row.max_probability) ? '' : ' · 最高单小时概率暂无';
   const risks = row.hazards.map(key => reasons[key]?.[0]).filter(Boolean);
   return rainText(row, local) + probability + total + (risks.length ? ' · ' + risks.join('、') : '');
  }));
 }

 function renderClothing(clothing) {
  const outfit = outfits[clothing?.band];
  const addons = clothing?.extras ?? [];
  const prefix = clothing?.uses_air_temperature ? '按气温：' : '';
  const short = addons.filter(key => !(key === 'cold' && clothing.band === 'freezing')
   && !(key === 'heat' && clothing.band === 'very_hot')).slice(0, 2).map(key => outfitExtras[key][0]);
  set('environmentClothing', (outfit ? prefix + outfit[0] : '气温暂无') + (short.length ? ' · ' + short.join('、') : ''));
  set('environmentClothingDetail', '穿衣建议：' + (outfit ? prefix + outfit[1] : '体感和气温暂无。')
   + addons.map(key => outfitExtras[key][1]).join(''));
 }

 function renderUV(uv, local, now) {
  const level = uv?.upcoming_level;
  const copy = sunCopy[level === 'extreme' ? 'very_high' : level] || sunCopy.unknown;
  const windows = uv?.intervals ?? [];
  const strong = uv?.focus?.end > now ? uv.focus : null;
  const digits = number(uv?.current) && uv.current > 0 && uv.current < 1 ? 2 : 1;
  metric('environmentUV', uv?.current, 'UVI', digits);
  set('environmentUVLevel', levels[uv?.level] || '');
  if ($('environmentUVLevel')) $('environmentUVLevel').dataset.uvLevel = uv?.level ?? 'unknown';
  set('environmentUVPeakInline', number(uv?.daily_max) ? (levels[uv?.level] ? ' · ' : '') + '峰值 ' + uv.daily_max.toFixed(1) : '');
  set('environmentUVMax', value(uv?.daily_max, ' UVI', 1));
  set('environmentSunAdvice', copy[0]);
  set('environmentUVFocus', strong ? '重点防晒 ' + local.span(strong.start, strong.end) : '');
  if ($('environmentUVFocus')) $('environmentUVFocus').hidden = !strong;
  set('environmentUVDetail', '今日重点防晒（UVI ≥ 3）：' + (windows.length
   ? windows.map(row => local.span(row.start, row.end) + '（峰值 ' + row.peak + '）').join('、')
   : '暂无达到阈值的已知时段。') + (number(uv?.clear_sky) ? ' 当前晴空估算 ' + uv.clear_sky + '，实际 UVI 暂无。' : ''));
  set('environmentSunDetail', '防晒建议：' + copy[1]);
 }

 function renderAdvice(id, state, label, summary, detail) {
  const marine = id === 'environmentMarineAssessment';
  const box = $(id);
  box.dataset.assessment = state;
  box.dataset.long = String(summary.replace(/[\s\u2060]/g, '').length > 22);
  set(marine ? 'environmentWaveLevel' : 'environmentAssessmentState', label || states[state]);
  set(id + 'Summary', summary);
  set(marine ? 'environmentWaveBasis' : 'environmentAssessmentBasis', detail);
 }

 function renderAssessment(data, local, {failed = false, loading = false, now, locationMessage}) {
  if (locationMessage) {
   renderAdvice('environmentAssessment', 'unknown', loading ? '正在读取' : states.unknown, locationMessage, '');
   list('environmentHazards', []);
   list('environmentAssessmentReasons', []);
   return;
  }
  const assessment = data.assistant?.assessment;
  const expired = data.status === 'stale' || data.cache === 'stale'
   || (number(assessment?.valid_until) && now >= assessment.valid_until);
  const futureWindows = row => row.periods?.filter(period => period.end > now);
  const active = row => row.periods ? row.current || futureWindows(row).length : !number(row.end) || row.end > now;
  const hazards = (assessment?.hazards ?? []).filter(active);
  const fallback = failed ? 'failed' : expired ? 'expired' : 'incomplete';
  const usable = assessment && Object.hasOwn(states, assessment.state);
  const staleConclusion = usable && assessment.state !== 'unknown' && (failed || expired || (assessment.state==='avoid'&&!hazards.length));
  const state = hazards.length ? 'avoid' : staleConclusion ? 'caution' : usable ? assessment.state : 'unknown';
  const primary = hazards.length ? hazards.slice(0, 2).map(row => row.code) : staleConclusion ? [fallback] : usable ? assessment.primary ?? [] : [fallback];
  const basis=assessment?.basis||{};
  const rain=data.assistant?.rain;
  // Keep the forecast window together when a narrow panel wraps.
  const horizon = '未\u2060来\u00a012\u00a0小\u2060时';
  const forecastPrecip = rain?.intervals?.length ? horizon + '有降水信号'
   : rain?.incomplete === false && Array.isArray(rain.intervals) ? horizon + '暂无降水信号' : '降水预报不完整';
  const metrics=[number(basis.wind_speed)?'风速 '+value(basis.wind_speed,' km/h',1):'',number(basis.gusts)?'阵风 '+value(basis.gusts,' km/h',1):'',number(basis.precipitation_mm)?'降水 '+value(basis.precipitation_mm,' mm',1):number(basis.rain_probability)?'降水概率 '+value(basis.rain_probability,'%'):[basis.weather,forecastPrecip].filter(Boolean).join(' · ')].filter(Boolean);
  const missing=assessment?.missing||[];
  const causes = primary.map(key => reasons[key]?.[0]).filter(Boolean);
  const detail = [...causes, ...(missing.length ? ['缺少 ' + missing.join('、')] : []), ...metrics].join(' · ');
  const pending = loading && !data.retrieved_at;
  let summary;
  if (hazards.length) {
   const risks = hazards.map(row => reasons[row.code]?.[0] || '天气风险');
   summary = (failed || expired ? '缓存提示，' : '') + risks.join('、') + '，请查看当地预警。';
  } else if (pending) summary = '正在获取天气…';
  else if (failed || expired || staleConclusion) summary = reasons[fallback][0] + '，请以最新预报为准。';
  else if (missing.length) summary = '缺少' + missing.join('、') + '数据。';
  else if (state === 'unknown') summary = (causes[0] || reasons.incomplete[0]) + '。';
  else if (state === 'good') summary = '核心指标未触发风险阈值，请另查当地预警。';
  else if (primary.length === 1 && ['cold','heat','wind','gusts'].includes(primary[0])) {
   summary = causes[0] + '，' + forecastPrecip + '。';
  } else summary = (causes.join('，') || '请查看天气详情和当地预警') + '。';
  renderAdvice('environmentAssessment', state, pending ? '正在读取' : states[state], summary, pending ? '' : detail);
  const describe = row => {
   const windows = futureWindows(row) ?? (number(row.start) ? [row] : []);
   const times = windows.map(window => local.span(window.start, window.end));
   if (row.current && times.length) times.unshift('当前');
   return (times.length ? times.join('、') + ' · ' : '') + reasons[row.code][1];
  };
  list('environmentHazards', hazards.filter(row => reasons[row.code]).map(row =>
   (failed || expired ? '缓存提示 · ' : '') + describe(row)));
  const details = (assessment?.reasons ?? []).filter(row => reasons[row.code] && active(row));
  if ((!usable || staleConclusion) && !details.some(row => row.code === fallback)) details.push({code: fallback});
  if (!details.length) details.push({code: state === 'good' ? 'calm' : 'incomplete'});
  list('environmentAssessmentReasons', pending ? [] : details.map(describe));
 }

 function render(data = {}, options = {}) {
  const now = Date.now() / 1000;
  const summary = data.assistant;
  const local = clock(zoneFor(data), now);
  const valid = data.data_kind === 'hourly_forecast' ? data.forecast_valid_at : data.observed_at;
  const sunKnown = number(summary?.sunrise) && number(summary?.sunset) && number(valid);
  const daylight = [0, 1].includes(summary?.is_day) ? summary.is_day === 1
   : sunKnown ? valid >= summary.sunrise && valid < summary.sunset : null;
  window.AnglrIcon.weather($('environmentWeatherIcon'), data.weather, daylight);
  set('environmentApparent', value(data.apparent_temperature, '°C'));
  metric('environmentWind', data.wind_speed, 'km/h', 1);
  set('environmentWindDirection', data.wind_speed === 0 ? '静风' : number(data.wind_direction)
   ? window.AnglrEnvironmentView.direction(data.wind_direction) : '');
  metric('environmentGusts', data.gusts, 'km/h', 1);
  set('environmentGustsNote', gustHint(data.gusts, data.wind_speed));
  metric('environmentPressure', data.pressure, 'hPa');
  const pressureName = pressureTypes[summary?.pressure_type] || '气压';
  set('environmentPressureLabel', pressureName);
  set('environmentPressureKind', pressureTypes[summary?.pressure_type] ? pressureName.replace('气压', '') : '');
  const trend = summary?.pressure_trend;
  const absDelta = trend ? Math.abs(trend.delta_hpa) : 0;
  const trendNote = trend
   ? (trend.direction === 'steady' ? '平稳' : trend.direction === 'up' ? '回升' : absDelta >= 2.5 ? '明显走低' : '缓降')
   : '';
  const change = trend && (trend.direction === 'steady' ? '≈ ' + value(absDelta, ' hPa', 1)
   : (trend.direction === 'up' ? '↑ ' : '↓ ') + value(absDelta, ' hPa', 1));
  set('environmentPressureTrend', trend ? '3h ' + change + (trendNote ? ' · ' + trendNote : '') : '');
  if ($('environmentPressureTrend')) {
   $('environmentPressureTrend').dataset.trend = trend
    ? (trend.direction === 'down' && absDelta >= 2.5 ? 'down-fast' : trend.direction)
    : 'unknown';
  }
  set('environmentPressureDetail', trend ? pressureName + ' ' + local.span(trend.start, trend.end)
   + ' · ' + directions[trend.direction] + ' ' + value(absDelta, ' hPa', 1)
   + (trend.interpolated ? '（末值按相邻小时插值）' : '') + '。气压用于辅助观察水体溶氧与天气变化。'
   : '同类型气压的未来3小时变化暂无。');
  metric('environmentHumidity', data.humidity, '%', 0);
  set('environmentHumidityNote', humidityHint(data.humidity));
  const visKm = number(summary?.visibility) ? summary.visibility / 1000 : null;
  metric('environmentVisibility', visKm, 'km', 1);
  set('environmentVisibilityNote', visibilityHint(visKm, number(summary?.visibility_at) ? local.label(summary.visibility_at) : ''));
  set('environmentSunrise', number(summary?.sunrise) ? '日出 ' + local.hour(summary.sunrise) : '日出 暂无');
  set('environmentSunset', number(summary?.sunset) ? '日落 ' + local.hour(summary.sunset) : '日落 暂无');
  const model = Date.parse(data.model_updated_at);
  set('environmentObservation', number(valid) ? (data.data_kind === 'hourly_forecast' ? '本时段预报 ' : '模型天气 ')
   + local.label(valid) + (number(model) ? ' · 模型更新 ' + local.label(model / 1000) : '')
   + (data.source === 'met-norway' ? '（北京时间）' : '') : '暂无');
  const source = $('environmentSource'), met = data.source === 'met-norway';
  if (source) {
   source.href = met ? 'https://www.met.no/en' : 'https://open-meteo.com/';
   source.textContent = '天气数据：' + (met ? 'MET Norway' : 'Open-Meteo');
  }
  renderRain(summary?.rain, local);
  renderClothing(summary?.clothing);
  renderUV(summary?.uv, local, now);
  renderAssessment(data, local, {...options, now});
 }

 window.AnglrHomeWeatherView = {render, zoneFor, renderAdvice, renderAssessment(data = {}, options = {}) {
  const now = Date.now() / 1000;
  renderAssessment(data, clock(zoneFor(data), now), {...options, now});
 }};
})();
