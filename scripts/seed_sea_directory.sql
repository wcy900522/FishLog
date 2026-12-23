-- Idempotent geographic directory, run after the sea schema is installed.
-- No spot, coordinate, service, operator, or publication grant is created.
INSERT INTO sea_areas (code,name) VALUES
 ('bohai','渤海'),('yellow_sea','黄海'),('east_china_sea','东海'),('south_china_sea','南海')
ON CONFLICT (code) DO NOTHING;
INSERT INTO sea_areas (code,name,parent_id)
SELECT 'bohai_bay','渤海湾',id FROM sea_areas WHERE code='bohai'
ON CONFLICT (code) DO NOTHING;
INSERT INTO sea_areas (code,name,parent_id)
SELECT 'northern_yellow_sea','黄海北部',id FROM sea_areas WHERE code='yellow_sea'
ON CONFLICT (code) DO NOTHING;
INSERT INTO sea_regions (code,name,kind,province,city,district) VALUES
 ('changhai','大连长海','administrative','辽宁省','大连市','长海县'),
 ('lvshunkou','大连旅顺','administrative','辽宁省','大连市','旅顺口区'),
 ('leting','唐山乐亭','administrative','河北省','唐山市','乐亭县'),
 ('changli','秦皇岛昌黎','administrative','河北省','秦皇岛市','昌黎县'),
 ('suizhong','葫芦岛绥中','administrative','辽宁省','葫芦岛市','绥中县'),
 ('binhai','天津滨海','administrative','天津市','天津市','滨海新区'),
 ('huanghua','沧州黄骅','administrative','河北省','沧州市','黄骅市')
ON CONFLICT (code) DO NOTHING;
