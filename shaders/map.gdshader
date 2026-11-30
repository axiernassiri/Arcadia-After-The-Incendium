shader_type canvas_item;
// Paradox-style province map.
// index_tex: province id per pixel (R + 256 * G). palette_tex row 0 = fill colour (alpha = strength),
// row 1 = owner key (R) used to draw thicker nation borders, row 2 = stripe colour (occupier or
// coloniser; alpha = 0 for none). id 0 = sea / open sky.
// fx_tex (tools/make_map_fx.py): R = distance to the nearest province edge (texels / 8, blurred),
// G = relief shading (0.5 = flat). Borders are iso-lines of R, anti-aliased with fwidth, so they
// stay smooth at every zoom instead of following the index's pixel staircase.

uniform sampler2D index_tex : filter_nearest, repeat_enable;   // repeat: the world loops east-west
uniform sampler2D terrain_tex : filter_linear, repeat_enable;
uniform sampler2D fx_tex : filter_linear, repeat_enable;
uniform sampler2D palette_tex : filter_nearest;
// tiling terrain materials (tools/make_terrain_materials.py) and where they lie (mat: grass, forest,
// rock, snow; mat2: sand, fields; baked by tools/make_map_fx.py). Where no material covers a pixel
// (sea, the abyss) the painted terrain colour shows.
uniform sampler2D mat_tex : filter_linear, repeat_enable;
uniform sampler2D mat2_tex : filter_linear, repeat_enable;
uniform sampler2D grass_tex : filter_linear_mipmap, repeat_enable;
uniform sampler2D forest_tex : filter_linear_mipmap, repeat_enable;
uniform sampler2D rock_tex : filter_linear_mipmap, repeat_enable;
uniform sampler2D snow_tex : filter_linear_mipmap, repeat_enable;
uniform sampler2D sand_tex : filter_linear_mipmap, repeat_enable;
uniform sampler2D fields_tex : filter_linear_mipmap, repeat_enable;
uniform bool use_materials = false;
// the sea (ground layer): fx_tex.a = how far out to sea; water_tex = wave heights
uniform bool use_water = false;
uniform sampler2D water_tex : filter_linear_mipmap, repeat_enable;
uniform vec3 shallow_colour = vec3(0.23, 0.50, 0.58);
uniform vec3 mid_colour = vec3(0.13, 0.33, 0.53);
uniform vec3 deep_colour = vec3(0.075, 0.19, 0.38);
uniform float water_texels = 260.0;   // map texels one wave tile covers (about)
const float SEA_RANGE = 110.0;        // matches tools/make_map_fx.py
uniform float material_texels = 150.0;   // map texels one material tile covers (about)
uniform float material_strength = 0.88;
uniform vec2 map_size = vec2(2000.0, 1092.0);
uniform int selected_id = -1;
uniform int hovered_id = -1;
uniform float border_width = 1.0;
uniform float doomsday = 0.0;
uniform float corruption = 0.0;   // 0..1 as the Eschaton nears: glitching bands, red veins, drained colour
uniform float stripe_scale = 7.0;
uniform float zoom = 1.0;
uniform sampler2D paper_tex : repeat_enable, filter_linear_mipmap;
uniform float paper_strength = 0.10;
uniform float relief_strength = 0.55;
uniform vec3 edge_colour = vec3(0.118, 0.285, 0.505);   // the open sea or sky past the map's edge
uniform bool wraps = true;        // the world loops east-west (no fade on the left and right)

const float FX_RANGE = 8.0;       // texels covered by fx_tex.r
const float PROVINCE_LINE_PX = 1.3;
const float NATION_LINE_PX = 2.6;

int id_at(vec2 uv) {
	vec4 c = texture(index_tex, uv);
	return int(round(c.r * 255.0)) + int(round(c.g * 255.0)) * 256;
}

float owner_of(int id) {
	if (id <= 0) {
		return -1.0;
	}
	return texelFetch(palette_tex, ivec2(id, 1), 0).r;
}

// a material tile, sampled twice (the second offset by half a tile) and mixed by large, slow noise,
// so the repeat doesn't show; offsets keep it periodic, so the looping world has no seam
vec3 material(sampler2D tex, vec2 p, float k) {
	vec3 a = texture(tex, p).rgb;
	vec3 b = texture(tex, p + vec2(0.5, 0.31)).rgb;
	return mix(a, b, k);
}

// coverage of a line of half-width `w` (texels) around the edge, anti-aliased over one screen pixel
float line_cover(float d, float w, float aa) {
	return 1.0 - smoothstep(w - aa, w + aa, d);
}

void fragment() {
	vec2 t = border_width / map_size;
	// the Eschaton nears: thin horizontal bands of the map slip sideways, flickering
	vec2 uv = UV;
	if (corruption > 0.0) {
		float band = floor(UV.y * 140.0) + floor(TIME * 7.0) * 13.0;
		float r = fract(sin(band * 12.9898) * 43758.5453);
		uv.x += (r - 0.5) * 0.006 * corruption * step(0.93 - 0.08 * corruption, r);
	}
	int id = id_at(uv);
	vec3 terr = texture(terrain_tex, uv).rgb;
	vec4 fx = texture(fx_tex, uv);
	vec3 col = terr;
	vec2 px_pos = uv * map_size;
	float paper = texture(paper_tex, px_pos / 384.0).r;

	// how many texels one screen pixel covers here, and the edge distance in texels
	float tex_per_px = max(fwidth(px_pos.x), 1e-4);
	// zoomed in (a texel bigger than a screen pixel), switch to the smoother distance channel so
	// the lines are curves, not the staircase of the province index
	float zin = clamp(1.0 / tex_per_px - 1.0, 0.0, 1.0);
	float d = mix(fx.r, fx.b, zin) * FX_RANGE;
	float aa = max(tex_per_px * 0.75, 0.35);
	// lines keep a steady width on screen, but never get thinner than the staircase they hide
	float w_prov = max(PROVINCE_LINE_PX * 0.5 * tex_per_px, mix(0.55, 0.95, zin));
	float w_nat = max(NATION_LINE_PX * 0.5 * tex_per_px, mix(0.85, 1.65, zin));
	float near_edge = step(d, w_nat + aa + 1.0);

	if (id > 0) {
		vec3 base = terr;
		if (use_materials) {
			vec4 m1 = texture(mat_tex, uv);
			vec4 m2 = texture(mat2_tex, uv);
			float msum = m1.r + m1.g + m1.b + m1.a + m2.r + m2.g;
			if (msum > 0.004) {
				// a whole number of tiles across the world, so the east-west loop has no seam
				float tiles_x = max(1.0, round(map_size.x / material_texels));
				vec2 p = vec2(uv.x * tiles_x, uv.y * map_size.y / (map_size.x / tiles_x));
				float k = smoothstep(0.38, 0.62, texture(paper_tex, uv * vec2(3.0, 3.0 * map_size.y / map_size.x)).r);
				vec3 mc = material(grass_tex, p, k) * m1.r + material(forest_tex, p, k) * m1.g
					+ material(rock_tex, p, k) * m1.b + material(snow_tex, p, k) * m1.a
					+ material(sand_tex, p, k) * m2.r + material(fields_tex, p, k) * m2.g;
				base = mix(terr, mc / msum, clamp(msum, 0.0, 1.0) * material_strength);
			}
		}
		vec4 fill = texelFetch(palette_tex, ivec2(id, 0), 0);
		// the political colour takes its light and texture from the ground beneath
		float lum = dot(base, vec3(0.299, 0.587, 0.114));
		float shade = use_materials ? clamp(0.66 + 0.68 * lum, 0.62, 1.15) : 0.70 + 0.38 * terr.r;
		col = mix(base, fill.rgb * shade, fill.a);
		vec4 stripe = texelFetch(palette_tex, ivec2(id, 2), 0);
		if (stripe.a > 0.0) {
			if (fract((px_pos.x + px_pos.y) / stripe_scale) < 0.45) {
				col = mix(col, stripe.rgb * shade, stripe.a);
			}
		}
		// relief: hill shading baked from the terrain, strongest on mountains
		col *= 1.0 + (fx.g - 0.5) * 2.0 * relief_strength;
		col *= mix(1.0 - paper_strength, 1.0 + paper_strength * 0.6, paper);
		// which kind of edge is close: another nation's (or the sea), or just another province
		float nation = 0.0;
		if (near_edge > 0.0) {
			// two rings of samples (2 and 4 texels out), so every pixel along the line finds the
			// other side and the thick line never drops out in steps
			float own = owner_of(id);
			for (int i = 0; i < 16; i++) {
				float a = float(i) * 0.392699 + (i >= 8 ? 0.19635 : 0.0);
				vec2 o = vec2(cos(a), sin(a)) / map_size * (i >= 8 ? 4.0 : 2.0);   // in map texels, at any zoom
				if (abs(owner_of(id_at(uv + o)) - own) > 0.001) {
					nation = 1.0;
				}
			}
		}
		float prov_line = line_cover(d, w_prov, aa);
		float nat_line = line_cover(d, w_nat, aa) * nation;
		float soft = mix(0.72, 0.84, clamp((1.6 - zoom) / 1.2, 0.0, 1.0)); // province lines soften when zoomed out
		col *= mix(1.0, soft, prov_line * (1.0 - nation));
		col = mix(col, mix(col * 0.30, vec3(0.085, 0.07, 0.06), 0.65), nat_line);   // mostly one ink colour, so the fill staircase underneath never shows
		if (id == hovered_id) {
			col = mix(col, vec3(1.0), 0.16);
		}
		if (id == selected_id) {
			float pulse = 0.5 + 0.5 * sin(TIME * 4.0);
			col = mix(col, vec3(1.0, 0.97, 0.85), 0.22 + 0.10 * pulse);
			col = mix(col, vec3(1.0, 0.96, 0.75), line_cover(d, w_nat * 1.15, aa));
		}
	} else {
		// open water / open sky: grain plus a slow shimmer, and a dark rim along the coast
		float wave = texture(paper_tex, px_pos / 520.0 + vec2(TIME * 0.004, TIME * 0.0025)).r;
		col *= mix(0.93, 1.05, wave * 0.6 + paper * 0.4);
		if (use_water) {
			// depth: turquoise shallows over the shelf, darkening to the deep ocean
			float depth = fx.a;
			vec3 dc = mix(mix(shallow_colour, mid_colour, smoothstep(0.0, 0.45, depth)), deep_colour, smoothstep(0.45, 1.0, depth));
			col = mix(col, dc * mix(0.94, 1.06, wave), 0.78);
			// ripples: two wave layers drifting against each other, lit from the north-west; a
			// whole number of tiles around the world, so the loop has no seam
			float tiles_x = max(1.0, round(map_size.x / water_texels));
			vec2 wp = vec2(uv.x * tiles_x, uv.y * map_size.y / (map_size.x / tiles_x));
			vec2 wp2 = wp * 2.0;
			vec2 drift1 = vec2(TIME * 0.006, TIME * 0.004);
			vec2 drift2 = vec2(-TIME * 0.009, TIME * 0.005);
			float e = 1.5 / 512.0;
			float h0 = texture(water_tex, wp + drift1).r + texture(water_tex, wp2 + drift2).r * 0.6;
			float hx = texture(water_tex, wp + drift1 + vec2(e, 0.0)).r + texture(water_tex, wp2 + drift2 + vec2(e, 0.0)).r * 0.6;
			float hy = texture(water_tex, wp + drift1 + vec2(0.0, e)).r + texture(water_tex, wp2 + drift2 + vec2(0.0, e)).r * 0.6;
			vec3 n = normalize(vec3(h0 - hx, h0 - hy, 0.32));
			float lit = dot(n, normalize(vec3(-0.5, -0.5, 0.7)));
			float near = smoothstep(0.55, 1.5, zoom);   // ripples and foam are for looking closely
			col *= 1.0 + (lit - 0.7) * 0.30 * near;
			col += vec3(0.85, 0.9, 0.95) * pow(max(lit, 0.0), 60.0) * 0.18 * near * (0.4 + 0.6 * depth);
			// foam: a broken white line along the shore that comes and goes with the swell
			float shore = depth * depth * SEA_RANGE;   // texels from land
			float band = 1.0 - smoothstep(0.5, 4.5, shore);
			float froth = texture(water_tex, wp * 6.0 + vec2(TIME * 0.02, -TIME * 0.015)).r;
			float pulse = 0.5 + 0.5 * sin(TIME * 1.3 - shore * 1.7);
			float foam = band * smoothstep(0.36, 0.62, froth * 0.7 + pulse * 0.45);
			col = mix(col, vec3(0.88, 0.93, 0.92), foam * 0.7 * near);
		}
		// the coast is a border like any other: the same ink line, centred on the shore, so both
		// sides of it are smooth
		col = mix(col, mix(col * 0.30, vec3(0.085, 0.07, 0.06), 0.65), line_cover(d, w_nat, aa) * 0.9);
	}

	if (doomsday > 0.0) {
		float l = dot(col, vec3(0.299, 0.587, 0.114));
		vec3 night = vec3(0.30, 0.12, 0.42) * (0.4 + l);
		col = mix(col, night, 0.6 * doomsday);
	}
	if (corruption > 0.0) {
		// colour drains toward a bruised grey-red, and red veins crawl slowly across land and sea
		float l = dot(col, vec3(0.299, 0.587, 0.114));
		col = mix(col, vec3(l) * vec3(0.85, 0.55, 0.55), 0.55 * corruption);
		float v = texture(paper_tex, px_pos / 260.0 + vec2(TIME * 0.006, -TIME * 0.004)).r;
		float vein = smoothstep(0.60, 0.64, v) * (1.0 - smoothstep(0.64, 0.69, v));
		col = mix(col, vec3(0.62, 0.02, 0.05), vein * corruption * 0.85);
		// and the far edges of the world darken
		vec2 dd = uv - 0.5;
		col *= 1.0 - corruption * 0.55 * smoothstep(0.25, 0.75, length(dd * vec2(1.0, 1.6)));
	}
	// past the north and south edges (and the sky's sides) the map melts into open sea or sky
	float fade = smoothstep(0.0, 0.045, UV.y) * smoothstep(0.0, 0.045, 1.0 - UV.y);
	if (!wraps) {
		fade *= smoothstep(0.0, 0.03, UV.x) * smoothstep(0.0, 0.03, 1.0 - UV.x);
	}
	col = mix(edge_colour, col, fade);
	COLOR = vec4(col, 1.0);
}
