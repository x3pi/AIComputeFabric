---
name: structural-eurocode
description: Structural steel, concrete anchor/pier foundation, guy-cable, and column erection kinematics verification (EN 1993-1-1 / EC3, EN 1992-4 / EC2, EN 10219, ISO 898-1, EN 12385-4) using englib structural helpers in calc.py.
license: MIT
metadata:
  audience: director
---

# Structural Steel, Anchor & Erection Engineering (Eurocode 3 / EC2)

Use this skill for load-bearing structural frames, masts, towers, buildings, guyed columns, concrete foundations/piers, heavy lifting/tilt-up erection mechanisms, and structural fasteners.

## 1. Applicable Standards & Partial Factors

- **Steel design & buckling**: `EN 1993-1-1` (EC3), partial factors `gamma_M0 = 1.0`, `gamma_M1 = 1.0`, `gamma_M2 = 1.25`.
- **Hollow & rolled sections**: `EN 10219` / `EN 10210` (SHS, RHS, CHS) and rolled wide-flange H-beams (`H150`–`H400`).
- **Bolted & pinned connections**: `ISO 898-1` (`4.6`, `5.6`, `8.8`, `10.9`, `12.9`) and `EN 1993-1-8` Section 3.13.
- **Wire ropes / guy cables**: `EN 12385-4` `6x36WS-IWRC` (1960 MPa), typical working safety factor `>= 3.0`.
- **Concrete anchors & piers**: `EN 1992-4` (EC2) Clause 7.2.1.4 concrete cone breakout (`gamma_Mc = 1.5`), footing overturning & sliding (`SF >= 1.5–2.0`).

## 2. Structural & Kinematic Helpers (`englib` / `englib_structural`)

Both `englib` and `englib_structural` expose these functions inside the `calc.py` sandbox:

- `englib.shs(b_mm, t_mm)` -> `{A_mm2, I_mm4, W_mm3, i_mm, kg_m}` (square hollow section, EN 10219 approx)
- `englib.rhs(h_mm, b_mm, t_mm)` -> `{A_mm2, Ix_mm4, Iy_mm4, Wx_mm3, Wy_mm3, ix_mm, iy_mm, kg_m}`
- `englib.chs(d_mm, t_mm)` -> `{A_mm2, I_mm4, W_mm3, i_mm, kg_m}` (circular hollow section)
- `englib.hbeam(name_or_dims)` -> `"H150".."H400"` or `(h, b, tw, tf)` -> `{A_mm2, Ix_mm4, Iy_mm4, Wx_mm3, Wy_mm3, ix_mm, iy_mm, kg_m}`
- `englib.wire_rope_6x36(d_mm, safety_factor=3.0)` -> `{d_mm, mbf_kN, wll_kN, EA_kN}`
- `englib.bolt_iso(d_mm, grade="8.8", shear_planes=1)` -> `{d_mm, As_mm2, Fv_Rd_kN, Ft_Rd_kN}`
- `englib.pin_ec3(d_mm, t_plate_mm, fy_MPa=355.0, fub_pin_MPa=600.0, shear_planes=2)` -> `{Fv_Rd_kN, Fb_Rd_kN, Rd_kN}`
- `englib.ec3_buckling(A_mm2, I_mm4, L_eff_mm, fy_MPa=355.0, curve="a", gamma_M1=1.0, E_MPa=210000.0)` -> `{lambda_bar, chi, N_b_Rd_kN, N_cr_kN}`
- `englib.stepped_column_flex(segments, P_axial_kN=0.0, H_top_kN=0.0, q_wind_kN_per_m=0.0, E_MPa=210000.0)` -> `{total_height_mm, tip_deflection_mm, first_order_deflection_mm, max_moment_kNm, min_N_cr_kN, amp_factor}` where `segments = [(L_mm, I_mm4, joint_rot_stiff_kNm_per_rad), ...]`
- `englib.p_delta_factor(N_Ed_kN, N_cr_kN)` -> `{alpha_cr, amp_factor}` (`EN 1993-1-1` Cl. 5.2.1)
- `englib.concrete_cone_ec2(h_ef_mm, fck_cube_MPa=30.0, cracked=False, gamma_Mc=1.5)` -> `{N_Rk_c_kN, N_Rd_c_kN}`
- `englib.pier_stability(W_pier_kN, B_mm, H_load_kN, arm_mm, mu=0.5, k_passive_kN=0.0)` -> `{SF_overturn, SF_slide, eccentricity_mm}`
- `englib.tilt_up_kinematics(L_col_mm, anchor_x_mm, anchor_z_mm, lug_s_mm, attach_s_mm=None, mass_kg=0.0, theta_deg=5.0)` -> `{T_cable_kN, F_cylinder_kN, R_hinge_kN, rope_len_mm}`
- `englib.hydraulic_thrust_kN(bore_mm, rod_mm=0.0, pressure_bar=210.0, extend=True, eta=0.9)` -> `float` (kN)

## 3. Canonical `calc.py` Workflow

1. Compute section properties (`shs` / `rhs` / `chs` / `hbeam`) using commercial standard dimensions.
2. Check member flexural buckling (`ec3_buckling`) and second-order P-Delta amplification (`stepped_column_flex` + `p_delta_factor`).
3. Verify base fasteners (`bolt_iso` / `pin_ec3`), guy ropes (`wire_rope_6x36`), or actuators (`tilt_up_kinematics` + `hydraulic_thrust_kN`).
4. Verify concrete breakout and foundation overturning/sliding (`concrete_cone_ec2` + `pier_stability`).
5. Save verified structural dimensions via `suite.set_param(...)` so `spec.md` and `plan.py` consume exact checked numbers:

```python
import englib

suite = englib.CalcSuite()
sec = englib.shs(400, 14)
buck = englib.ec3_buckling(sec["A_mm2"], sec["I_mm4"], L_eff_mm=12000, fy_MPa=355, curve="a")
suite.set_param("col_b_mm", 400)
suite.set_param("col_t_mm", 14)
suite.check("EC3-BUCKLE", lambda: (buck["N_b_Rd_kN"] >= 450.0, f"N_b,Rd={buck['N_b_Rd_kN']:.1f} kN"), text="Column buckling capacity >= 450 kN")
suite.emit()
```

