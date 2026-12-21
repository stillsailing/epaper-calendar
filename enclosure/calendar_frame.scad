// 3D-printable frame for the e-paper calendar (GDEP073E01 + DESPI-C73 + ESP32-L).
// Units: mm. X = the panel's long edge, Y = its short edge, Z = depth from the
// front face (Z = 0 is the viewing side). Measurements and assumptions are
// recorded in docs/enclosure.md; values marked "not measured" must be checked
// against the real parts before printing.
//
// Export one part at a time, e.g.:
//   openscad -D 'part="frame"' -o .build/enclosure/frame.stl enclosure/calendar_frame.scad
//
// Stack, front to back: frame face | panel | foam tape | plate (everything
// electrical on its back) | free space | lid. The lid is screwed to the frame's
// corner bosses and presses the plate's pillars, which clamp the panel through
// the foam.
//
// Since 2026-12-10 the plate's back carries all of it (user's choice): the three
// boards on M2.5 standoffs through holes drilled at assembly, and the cell, the
// TP4056 charge board and the buck-boost regulator on double-sided tape. Nothing
// hangs from the lid any more, so the lid comes off without pulling any wire.
// The ESP32-L's USB-C faces the -X wall and the TP4056's the +X wall; both
// openings are drilled after assembly, to `prog_hole` / `charge_hole` below.

part = "assembly"; // [assembly, exploded, frame, plate, lid, foot, panel, boards, keypad, battery, power]
// true: export each part at its assembly position (used by build_viewer.py).
placed = false;

/* [Panel: measured] */
panel_w = 170.2;
panel_h = 111.2;
panel_t = 0.91;

/* [Panel: active area size from the datasheet (vendor/panel-spec.png), offset measured] */
active_w = 160.0;  // 800 x 0.2 mm
active_h = 96.0;   // 480 x 0.2 mm
// Active-area offset from the panel's left edge and from its bottom (FPC) edge.
// The datasheet gives the size but no offset. The user read the borders on
// 2026-12-09: 4.5 left, 4.5 right, 4.5 top, 10 bottom. The size fixes the sums
// (left + right = 10.2, top + bottom = 15.2), so every reading is short by the
// same amount -- the edge of the image is hard to catch exactly. Left and right
// read equal, so the area is centred across; top and bottom differ by 5.5, so
// it sits high on the panel, the wider border being the FPC bonding edge. The
// 0.7 missing from the vertical pair is split evenly: 4.85 top, 10.35 bottom.
active_x = (panel_w - active_w) / 2;  // 5.1, confirmed symmetric
active_y = 10.35;                     // from the bottom (FPC) edge, not centred

/* [Flex cable: bottom edge, 30 mm gap (user, 2026-12-03)] */
// The FPC leaves the panel's bottom edge, in the middle (vendor/settled.png).
fpc_w = 30;      // width of the gap left for it
fpc_x = 0;       // gap centre, relative to the panel centre
fpc_reach = 15;  // how far the plate opening extends behind the panel

/* [Frame] */
// Outer size, matched to the 200 x 140 mm sheet the user cut on 2026-12-08 so
// it can be the back cover without trimming. border_x/border_y follow from it.
outer_w = 200;
outer_h = 140;
face_t = 2.0;         // front face thickness
wall = 2.4;
corner_r = 4;
clear = 0.3;          // panel pocket clearance per side
window_margin = 0.8;  // window extends past the active area per side
lip_t = 1.2;          // ridge that locates the panel
foam_t = 1.0;         // foam tape between panel and plate
plate_t = 3.0;        // the user's own 3 mm sheet (measured 2026-12-09)
// Free depth behind the plate: boards, Dupont wires, cell. Never measured --
// the user accepted the 22 mm estimate on 2026-12-09 rather than hold the quote
// for it, so this is a design choice now, not a placeholder. If the stack turns
// out taller at assembly, this is the one number that changes the frame's size.
electronics_h = 22;
lid_t = 3.0;          // the user cuts the back cover from their own sheet
// The user drills the two USB openings after assembly (2026-12-09), which is
// the safe order anyway: the boards sit wherever they fit. Set true to cut them
// from the model instead, from the board positions below.
usb_slots = false;
fit = 0.3;            // gap between printed parts

/* [Screws: M3 self-tapping into the bosses] */
boss_d = 8;
pilot_d = 2.5;        // 4.0 for M3 heat-set inserts
pilot_depth = 12;
screw_d = 3.4;
screw_head_d = 6.4;
screw_head_t = 1.2;

/* [Boards on the back of the plate: the 2026-12-10 layout] */
// Nothing on the plate holds the boards: at assembly, hold each board where it
// fits, drill through its mounting holes into the plate (PLA drills cleanly) and
// fix it on M2.5 standoffs, or with foam tape.
// [length (X), width (Y), PCB thickness, standoff height, x, y, rotation 0].
//
// The positions are a real layout, not just a clearance check, and they follow
// from where each board's connector has to end up (docs/enclosure.md):
//   - ESP32-L hugs the -X wall so its USB-C can reach a drilled hole, with its
//     "top" pin row (the one the key module and the orange 2x3 are on) facing
//     +Y, i.e. the key module, so the 9-wire ribbon stays short. Plugged into
//     the DESPI-C73 the pair would be about 100 mm long and push the USB-C into
//     the key module, so an 8-wire lead joins them instead.
//   - DESPI-C73 straddles the plate's flex-cable slot at the bottom centre; its
//     8-pin header looks at the ESP32-L's +X edge, 12 mm away.
//   - DS3231 sits right under the ESP32-L's "bottom" row, whose SDA/SCL end is
//     at the -X (USB) end, so I2C is the shortest run on the plate.
// Standoffs are 3 mm, not 5: a female Dupont plug on a 2.54 mm header stands
// `dupont_h` above the PCB, and that is what sets `electronics_h`.
esp32_board = [68, 53, 1.6, 3, -62, 8, 0];    // ESP32-L, measured 2026-12-09; USB-C on its -X edge
adapter_board = [32, 42, 1.6, 3, 0, -24, 0];  // DESPI-C73, from vendor/settled.png; FPC socket on its -Y edge
ds3231_board = [38, 22, 1.6, 3, -72, -34, 0]; // DS3231 module, the common ZS-042 size
esp32_usb_h = 3.2;                            // ESP32-L's USB-C receptacle height above its PCB
dupont_h = 15;                                // female Dupont plug on an upright male header, above the PCB
dupont_flat = 6;                              // the same plug lying down, on the charge board's bent pins
prog_slot_len = 30;                           // -X wall slot for the programming plug, along Y

/* [Buttons on the top edge: HS-KEY7P, measured 2026-12-09] */
// The button module's PCB stands parallel to the top wall with its switches
// facing it. It slides into two grooved guides from the back; the lid holds
// it in. Seen from the front, left to right: month view, previous festival,
// previous day, today, next day, next festival, unused (docs/hardware.md). Frame X points
// to the viewer's left, so the largest offset is the leftmost key.
// The user measured the strip at 147 x 12 mm with 6 x 6 mm switches standing
// 5 mm off the PCB on a 3.5 mm base: the common 6x6x5 tact switch, whose stem
// is 3.5 mm across. First to seventh key centre came out 132 mm, so the pitch
// is exactly 22 and the end switch sits 4.5 mm from the short edge (read as 4,
// the same half-millimetre short as the panel borders).
keypad_x = 0;                 // module centre along the top edge
keypad_w = 147;               // module PCB width, along the edge
keypad_h = 12;                // module PCB height, front to back
keypad_pcb_t = 1.6;
switch_body = 6;              // switch body, square
key_span = 132;               // first to seventh key centre
key_count = 7;
key_zoff = keypad_h / 2;      // key centre from the module's front edge: keys are centred
switch_h = 5;                 // PCB surface to the top of the switch stem
switch_base_h = 3.5;          // PCB surface to the top of the switch body
key_hole_d = 4.2;             // the stem is 3.5 mm across
key_wall = 1.2;               // wall thickness left in the button recess
keypad_guide_w = 3;

/* [Cell and the two power boards, taped to the back of the plate] */
// The chain is cell -> TP4056 charge board -> buck-boost regulator -> the
// ESP32-L's orange 2x3 header (docs/hardware.md, preview/wiring.html), and the
// layout follows it, right to left across the plate:
//   - the cell and the charge board are neighbours, because the cell's leads are
//     already soldered to B+/B- and their length is fixed;
//   - the charge board hugs the +X wall so its USB-C can reach a drilled hole;
//   - the regulator sits in the band above the ESP32-L, 2.5 mm off its top edge
//     and turned 180 degrees from how vendor/power-boards.png shows it, so OUT
//     lands over the orange 2x3 header and VIN faces the charger. The 3.3 V pair
//     -- the one run where drop and transients matter, the 470 uF cap not being
//     fitted yet -- is then about 15 mm, the shortest wire in the box. That
//     leaves the long run on the charger's output instead, which is the right
//     way round: the regulator's own caps sit at both of its ends.
// +X is the viewer's right seen from the back, which is how the plate is drawn
// in enclosure/plate-layout.pdf.
battery = [50, 34, 8];         // pouch length (X), width (Y), thickness; measured 2026-12-09
battery_xy = [46, -40];        // centre; the leads come off a short edge, toward the charger
// Neither power board is measured. These are reserved envelopes with about a
// millimetre of margin on the common sizes (Type-C TP4056 boards are 26 x 17,
// this class of regulator 24 x 17); nothing else depends on them, so if the real
// boards differ, only these four numbers change.
charger = [26, 18];            // TP4056: USB-C on its +X edge, the four bent pins on its -X edge
charger_xy = [83, -10];
charger_h = 5;                 // PCB plus the USB-C shell
regulator = [25, 18];          // turned 180 degrees: OUT/GND on its -X edge, VIN/EN/GND on +X
regulator_xy = [-82, 46];
regulator_h = 4;               // PCB plus the 1.5 uH inductor
bulk_cap = [8, 12];            // the 470 uF across OUT/GND, standing up: diameter, height
power_pcb_t = 1.6;
usb_c = [9, 3.2];              // receptacle width (Y), height (Z)
usb_plug = [12.5, 7];          // USB-C plug body, width by height: both openings fit it
charge_slot_len = 24;          // +X wall slot for the charging plug, along Y
tape_t = 1;                    // double-sided tape under the cell and the two boards

/* [Lid] */
keyhole_dx = 50;      // wall-hanging keyholes, distance from the centre

/* [Stand] */
tilt = 15;            // lean back from vertical, degrees
foot_w = 20;
foot_d = 60;
foot_base = 3;

$fn = 48;

// Derived dimensions.
pocket_w = panel_w + 2 * clear;
pocket_h = panel_h + 2 * clear;
border_x = (outer_w - pocket_w) / 2;  // 14.6
border_y = (outer_h - pocket_h) / 2;  // 14.1
inner_w = outer_w - 2 * wall;
inner_h = outer_h - 2 * wall;
z_plate = face_t + panel_t + foam_t;
z_lid = z_plate + plate_t + electronics_h;
depth = z_lid + lid_t;
window_w = active_w + 2 * window_margin;
window_h = active_h + 2 * window_margin;
// The active area sits 2.75 mm above the panel centre, and the pocket stays
// centred in the frame, so the window does too: the visible border comes out
// 16.6 at the sides, 16.4 above and 21.9 below. Framers cut mats bottom-heavy
// on purpose, so that reads as deliberate; recentring the window instead would
// push the pocket down into the bottom wall, leaving no room for the posts.
window_c = [-panel_w / 2 + active_x + active_w / 2, -panel_h / 2 + active_y + active_h / 2];
boss_xy = [inner_w / 2 - boss_d / 2, inner_h / 2 - boss_d / 2];
// The two USB openings, as [Y along the wall from the frame centre, Z from the
// front face] of the receptacle centre. Both boards now sit on the plate, so
// both openings are plain closed slots usb_plug wide and high; the user drills
// them after assembly (usb_slots = false), which is why these are echoed.
// Programming: the ESP32-L's USB-C in the -X wall. Charging: the TP4056's in +X.
plate_back = z_plate + plate_t;
prog_hole = [esp32_board[5], plate_back + esp32_board[3] + esp32_board[2] + esp32_usb_h / 2];
charge_hole = [charger_xy[1], plate_back + tape_t + power_pcb_t + usb_c[1] / 2];
prog_slot = [max(prog_slot_len, usb_plug[0] + 2 * fit), usb_plug[1] + 2];      // Y, Z
charge_slot = [max(charge_slot_len, usb_plug[0] + 2 * fit), usb_plug[1] + 2];  // Y, Z
// Posts the plate rests on, along the top and bottom edges between the panel
// ridge and the wall, clear of the FPC gap and the button module. Nothing
// clamps the plate: the double-sided foam tape bonds it to the panel, and the
// posts only set its depth while that tape is pressed on.
post_d = 6;
// Near the ends so the top pair stays clear of the button module.
post_xy = [pocket_w / 2 - 2, pocket_h / 2 + lip_t + 0.4 + post_d / 2];
// The plate is a flat rectangle the user saws from the same 3 mm sheet. Its top
// edge stops short of the top bosses and the button guides, so only the two
// bottom corners need notching; cutting it to full height instead would mean
// four notches and a 154 mm slot along the top for the guides.
boss_clear = boss_d / 2 + fit;
plate_w = inner_w - 2 * fit;
plate_top = boss_xy[1] - boss_clear;
plate_bottom = -(inner_h / 2 - fit);
plate_h = plate_top - plate_bottom;
plate_y = (plate_top + plate_bottom) / 2;  // not centred: mark which edge is up
plate_notch = [inner_w / 2 - fit - (boss_xy[0] - boss_clear), boss_clear * 2];

// Button module, derived.
key_pitch = key_span / (key_count - 1);                      // 22 exactly
key_edge = (keypad_w - key_span - switch_body) / 2;          // body to short edge: 4.5
key_offsets = [for (i = [0 : key_count - 1]) -key_span / 2 + i * key_pitch];
// The switch body is wider than its hole, so it stops against the wall: that
// sets the PCB's depth and leaves the stem key_proud past the thinned wall.
key_proud = switch_h - switch_base_h - key_wall;
keypad_z0 = z_lid - fit - keypad_h;  // module front edge; the lid caps the back edge
key_z = keypad_z0 + key_zoff;
pcb_front_y = inner_h / 2 - switch_base_h;  // switch side of the PCB
pcb_back_y = pcb_front_y - keypad_pcb_t;
keypad_guide_y = pcb_back_y - fit - 1.6;                     // guides' inner face
keypad_span = keypad_w / 2 + fit + keypad_guide_w;           // half-width incl. guides

foot_slot = depth + 0.6;
foot_pivot = [foot_d * 0.55, foot_base];  // back-bottom corner of the slot (Y, Z)

echo(outer_size = [outer_w, outer_h, depth]);
// Read by enclosure/build_viewer.py.
echo(viewer = [
  ["outer", [outer_w, outer_h, depth]],
  ["stack", [face_t, panel_t, foam_t, plate_t, electronics_h, lid_t]],
  ["z", [face_t, z_plate, z_lid]],
  ["panel", [panel_w, panel_h, panel_t]],
  ["active", [active_w, active_h, window_c[0], window_c[1]]],
  ["fpc_w", fpc_w],
  ["esp32_board", esp32_board],
  ["adapter_board", adapter_board],
  ["ds3231_board", ds3231_board],
  ["foot", [foot_w, foot_d, foot_base, foot_slot, foot_pivot[0], foot_pivot[1], tilt]],
  ["keypad", [keypad_w, keypad_h, len(key_offsets)]],
  ["battery", battery],
  ["charger", [charger[0], charger[1], charger_h]],
  ["regulator", [regulator[0], regulator[1], regulator_h]],
  ["usb_holes", [prog_hole[0], prog_hole[1], charge_hole[0], charge_hole[1]]],
  ["dupont", [dupont_h, esp32_board[3]]]
]);
// Read by enclosure/plate_layout.py, which draws the back of the plate 1:1.
echo(layout = [
  ["plate", [plate_w, plate_h, plate_y, plate_t]],
  ["notch", plate_notch],
  ["fpc", [fpc_x, fpc_w + 2, plate_bottom, -pocket_h / 2 + fpc_reach]],
  ["inner", [inner_w, inner_h]],
  ["boss", [boss_xy[0], boss_xy[1], boss_d]],
  ["post", [post_xy[0], post_xy[1], post_d]],
  ["esp32", esp32_board],
  ["adapter", adapter_board],
  ["ds3231", ds3231_board],
  ["battery", [battery_xy[0], battery_xy[1], battery[0], battery[1], battery[2]]],
  ["charger", [charger_xy[0], charger_xy[1], charger[0], charger[1], charger_h]],
  ["regulator", [regulator_xy[0], regulator_xy[1], regulator[0], regulator[1], regulator_h]],
  ["prog_hole", prog_hole],
  ["charge_hole", charge_hole],
  ["usb_plug", usb_plug],
  ["keypad", [keypad_x, keypad_w, keypad_guide_y, key_span, key_count]],
  ["depth", [electronics_h, dupont_h, plate_back, z_lid]]
]);
assert(post_xy[1] + post_d / 2 < inner_h / 2 - 0.5, "posts collide with the wall; raise outer_h");
assert(norm([boss_xy[0] - post_xy[0], boss_xy[1] - post_xy[1]]) > boss_d / 2 + fit + post_d / 2,
       "the plate posts collide with the screw bosses");
assert(post_xy[0] - post_d / 2 > fpc_x + fpc_w / 2, "posts collide with the FPC gap");
assert(key_proud > 0.1, "key_wall too thick: the stem will not clear it");
assert(key_hole_d + 0.5 < switch_body, "key hole wider than the switch body, which must stop on the wall");
assert(key_pitch > key_hole_d + 1, "key holes too close together");
assert(keypad_z0 > face_t, "button module taller than the frame depth");
assert(abs(keypad_x) + keypad_span + fit < post_xy[0] - post_d / 2, "button guides collide with the plate posts");
// Everything electrical now sits on the back of the plate, so one set of checks
// covers it all: on the plate, inside the walls, clear of the corner bosses, of
// the button module and of each other, and low enough that the lid still closes.
// The plate's four support posts are NOT checked: they stand in front of the
// plate (z_plate tall), so nothing taped to its back can reach them.
function board_box(b) = let(e = b[6] % 180 == 0 ? [b[0], b[1]] : [b[1], b[0]])
  [b[4] - e[0] / 2, b[5] - e[1] / 2, b[4] + e[0] / 2, b[5] + e[1] / 2];
function overlaps(a, b) = a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
function box(size, xy) = [xy[0] - size[0] / 2, xy[1] - size[1] / 2, xy[0] + size[0] / 2, xy[1] + size[1] / 2];
function keypad_clear_box() = [keypad_x - keypad_span, keypad_guide_y - fit, keypad_x + keypad_span, inner_h / 2];
function inside(b) = max(abs(b[0]), abs(b[2])) < inner_w / 2 - fit && max(abs(b[1]), abs(b[3])) < inner_h / 2 - fit;
function hits_bosses(b) = let(m = fit + boss_d / 2)
  [for (sx = [-1, 1], sy = [-1, 1])
    if (overlaps(b, [sx * boss_xy[0] - m, sy * boss_xy[1] - m, sx * boss_xy[0] + m, sy * boss_xy[1] + m])) 1] != [];
function on_plate(b) = b[1] > plate_bottom && b[3] < plate_top
  && max(abs(b[0]), abs(b[2])) < plate_w / 2;
battery_box = box(battery, battery_xy);
charger_box = box(charger, charger_xy);
regulator_box = box(regulator, regulator_xy);
boards = [esp32_board, adapter_board, ds3231_board];
// Every item on the plate's back, with the height it needs above the plate.
plate_items = concat(
  [for (b = boards) [board_box(b), b[3] + b[2] + dupont_h, "a board"]],
  // The two power boards take dupont_flat, not dupont_h: the charge board's pins
  // are bent over, so a plug lies down on them, and the regulator's wires are
  // soldered. What stands tall on the regulator is the 470 uF cap.
  [[battery_box, tape_t + battery[2], "the cell"],
   [charger_box, tape_t + charger_h + dupont_flat, "the charge board"],
   [regulator_box, tape_t + max(power_pcb_t + bulk_cap[1], regulator_h + dupont_flat), "the regulator"]]);
for (b = boards)
  assert(b[6] == 0, "board stand-ins are not rotated; swap length and width instead");
for (it = plate_items) {
  assert(inside(it[0]), str(it[2], " is outside the walls"));
  assert(on_plate(it[0]), str(it[2], " hangs off the plate"));
  assert(!hits_bosses(it[0]), str(it[2], " collides with a corner boss"));
  assert(!overlaps(it[0], keypad_clear_box()), str(it[2], " runs into the button module"));
  // What has to fit above the plate: the part itself, plus a female Dupont plug
  // on whatever header it has. That is what fixes electronics_h at 22.
  assert(it[1] < electronics_h - 1, str(it[2], " is too tall for electronics_h"));
}
for (i = [0 : len(plate_items) - 2], j = [i + 1 : len(plate_items) - 1])
  assert(!overlaps(plate_items[i][0], plate_items[j][0]),
         str(plate_items[i][2], " overlaps ", plate_items[j][2]));
// The flex cable comes up through the plate's slot straight into the adapter's
// socket, so the adapter is the only thing allowed over the slot.
fpc_box = [fpc_x - (fpc_w + 2) / 2, plate_bottom, fpc_x + (fpc_w + 2) / 2, -pocket_h / 2 + fpc_reach];
for (it = plate_items) assert(it[0] == board_box(adapter_board) || !overlaps(it[0], fpc_box),
  str(it[2], " sits over the flex-cable slot"));
if (usb_slots) {
  assert(inner_w / 2 - charger_box[2] < 3, "the charge board's USB-C edge is too far from the +X wall");
  assert(inner_w / 2 + board_box(esp32_board)[0] < 3, "ESP32-L's USB-C edge too far from the -X wall");
  for (h = [[prog_hole, prog_slot], [charge_hole, charge_slot]]) {
    assert(abs(h[0][0]) + h[1][0] / 2 < boss_xy[1] - boss_d / 2 - 1, "a USB opening runs into a boss");
    assert(h[0][1] + h[1][1] / 2 < z_lid - 2, "a USB opening runs into the lid");
    assert(h[0][1] - h[1][1] / 2 > plate_back - 1, "a USB opening runs into the plate");
  }
}
assert(plate_top > post_xy[1] - post_d / 2 + 1, "the plate no longer reaches the top posts");

module rounded_rect(w, h, r, t) {
  linear_extrude(t) offset(r) square([w - 2 * r, h - 2 * r], center = true);
}

module at_corners(xy) {
  for (sx = [-1, 1], sy = [-1, 1]) translate([sx * xy[0], sy * xy[1], 0]) children();
}

// A cylinder at each boss position merged into the wall corner.
module boss_shape(d, h) {
  for (sx = [-1, 1], sy = [-1, 1]) translate([sx * boss_xy[0], sy * boss_xy[1], 0]) {
    cylinder(d = d, h = h);
    translate([sx > 0 ? 0 : -d / 2, sy > 0 ? 0 : -d / 2, 0]) cube([d / 2, d / 2, h]);
  }
}

// Window through the face, with a 45° bevel opening toward the viewer. Printed
// face down, the bevel is a 45° overhang and needs no support.
module window_cut() {
  bevel = min(face_t - 0.4, 1.6);
  translate([window_c[0], window_c[1], 0]) {
    hull() {
      translate([0, 0, -0.01]) linear_extrude(0.01)
        square([window_w + 2 * bevel, window_h + 2 * bevel], center = true);
      translate([0, 0, bevel]) linear_extrude(0.01) square([window_w, window_h], center = true);
    }
    translate([0, 0, bevel - 0.01]) linear_extrude(face_t) square([window_w, window_h], center = true);
  }
}

// Grooved guides on the inside of the top wall, one at each end of the module.
module keypad_guides() {
  grip = 1.0;
  for (s = [-1, 1]) difference() {
    translate([keypad_x + (s > 0 ? keypad_w / 2 - grip : -keypad_span), keypad_guide_y, face_t])
      cube([keypad_guide_w + fit + grip, inner_h / 2 - keypad_guide_y + 0.01, z_lid - face_t]);
    translate([keypad_x + (s > 0 ? keypad_w / 2 - grip - 0.01 : -(keypad_w / 2 + fit)),
               pcb_back_y - fit, keypad_z0])
      cube([grip + fit + 0.01, keypad_pcb_t + 2 * fit, z_lid]);
  }
}

// Key holes through the top wall, in a shallow recess on the outside.
module keypad_cut() {
  xs = [for (k = key_offsets) keypad_x + k];
  translate([keypad_x - keypad_w / 2, inner_h / 2 + key_wall, keypad_z0 + 0.5])
    cube([keypad_w, wall, keypad_h - 1]);
  for (x = xs) translate([x, inner_h / 2 - 1, key_z]) rotate([-90, 0, 0])
    cylinder(d = key_hole_d, h = wall + 2);
}

module frame() {
  difference() {
    union() {
      difference() {
        rounded_rect(outer_w, outer_h, corner_r, z_lid);
        translate([0, 0, face_t]) rounded_rect(inner_w, inner_h, max(corner_r - wall, 0.5), z_lid);
      }
      boss_shape(boss_d, z_lid);
      at_corners(post_xy) cylinder(d = post_d, h = z_plate);
      keypad_guides();
      // Ridge that locates the panel, open where the flex cable leaves.
      translate([0, 0, face_t]) difference() {
        linear_extrude(panel_t + foam_t - 0.3) difference() {
          square([pocket_w + 2 * lip_t, pocket_h + 2 * lip_t], center = true);
          square([pocket_w, pocket_h], center = true);
        }
        translate([fpc_x - fpc_w / 2, -pocket_h / 2 - lip_t - 1, -1]) cube([fpc_w, lip_t + 2, 10]);
      }
    }
    window_cut();
    keypad_cut();
    if (usb_slots) {
      // Both openings are closed slots with rounded ends, level with their
      // board's receptacle: charging in the +X wall, programming in the -X wall.
      // Printed face down, a slot's top bridges.
      for (s = [[1, charge_hole, charge_slot], [-1, prog_hole, prog_slot]])
        translate([s[0] * (inner_w / 2 - 1), s[1][0], s[1][1]]) rotate([0, s[0] * 90, 0])
          linear_extrude(wall + 2) hull()
            for (e = [-1, 1]) translate([0, e * (s[2][0] - s[2][1]) / 2]) circle(d = s[2][1]);
    }
    at_corners(boss_xy) translate([0, 0, z_lid - pilot_depth]) cylinder(d = pilot_d, h = pilot_depth + 1);
  }
}

// The user's own 3 mm sheet, not printed: a plain rectangle with the two bottom
// corners notched off the bosses and one slot for the flex cable. Modeled in
// place so the viewer and the asserts see the real part.
module plate() {
  difference() {
    translate([0, plate_y, 0]) linear_extrude(plate_t)
      square([plate_w, plate_h], center = true);
    for (sx = [-1, 1]) translate([sx * (inner_w / 2 - fit - plate_notch[0] / 2),
                                  plate_bottom + plate_notch[1] / 2, -1])
      cube([plate_notch[0] + 0.02, plate_notch[1] + 0.02, plate_t + 2], center = true);
    // Opening for the flex cable, from the bottom edge to behind the panel.
    translate([fpc_x - (fpc_w + 2) / 2, plate_bottom - 1, -1])
      cube([fpc_w + 2, -pocket_h / 2 - plate_bottom + 1 + fpc_reach, plate_t + 2]);
  }
}

module keyhole() {
  cylinder(d = 8, h = lid_t + 2);
  hull() {
    cylinder(d = 4, h = lid_t + 2);
    translate([0, 8, 0]) cylinder(d = 4, h = lid_t + 2);
  }
}

// Modeled with the inner side at Z = 0; print it as modeled (outer side up).
module lid() {
  difference() {
    rounded_rect(outer_w, outer_h, corner_r, lid_t);
    // Plain through-holes: a sawn sheet takes pan-head screws, not countersunk.
    at_corners(boss_xy) translate([0, 0, -1]) cylinder(d = screw_d, h = lid_t + 2);
    for (sx = [-1, 1]) translate([sx * keyhole_dx, outer_h / 2 - 25, -1]) keyhole();
  }
}

// Desk stand; print two. The frame's bottom edge sits in the slot, leaning
// back by `tilt`.
module foot() {
  fw = foot_w; fd = foot_d; base_t = foot_base;
  slot = foot_slot;
  front = 3; back = 4; hold = 14;
  pivot = [0, foot_pivot[0], foot_pivot[1]];
  intersection() {
    difference() {
      hull() {
        cube([fw, fd, base_t]);
        translate(pivot) rotate([-tilt, 0, 0])
          translate([0, -(front + slot), -base_t]) cube([fw, front + slot + back, hold + base_t]);
      }
      translate(pivot) rotate([-tilt, 0, 0]) translate([-1, -slot, 0]) cube([fw + 2, slot, hold + 40]);
    }
    translate([-1, -1, 0]) cube([fw + 2, fd + 2, 100]);
  }
}

// Stand-ins for previews; not printed.
module panel_dummy() {
  translate([-panel_w / 2, -panel_h / 2, face_t]) cube([panel_w, panel_h, panel_t]);
}

// PCB outlines on their standoffs (plate coordinates), with the ESP32-L's USB-C.
module board_dummies() {
  for (b = [esp32_board, adapter_board, ds3231_board])
    translate([b[4], b[5], plate_t + b[3]]) translate([-b[0] / 2, -b[1] / 2, 0])
      cube([b[0], b[1], b[2]]);
  translate([esp32_board[4] - esp32_board[0] / 2 - 1, esp32_board[5] - usb_c[0] / 2,
             plate_t + esp32_board[3] + esp32_board[2]])
    cube([8, usb_c[0], esp32_usb_h]);
}

// Pouch cell, taped to the plate's back (plate coordinates, Z = 0 at its front).
module battery_dummy() {
  translate([battery_xy[0], battery_xy[1], plate_t + tape_t])
    linear_extrude(battery[2]) offset(2) square([battery[0] - 4, battery[1] - 4], center = true);
}

// The two power boards, also taped to the plate's back: the TP4056 with its
// USB-C on the +X edge and its four bent pins on the -X edge, the regulator
// turned round so OUT/GND face -X, with the 470 uF cap standing on that end.
module power_dummy() {
  translate([charger_xy[0], charger_xy[1], plate_t + tape_t]) {
    translate([-charger[0] / 2, -charger[1] / 2, 0]) cube([charger[0], charger[1], power_pcb_t]);
    translate([charger[0] / 2 - 7.5, -usb_c[0] / 2, power_pcb_t]) cube([8, usb_c[0], usb_c[1]]);
    for (i = [0 : 3]) translate([-charger[0] / 2 - 2, -6 + i * 4, power_pcb_t]) cube([3, 1, 1]);
  }
  translate([regulator_xy[0], regulator_xy[1], plate_t + tape_t]) {
    translate([-regulator[0] / 2, -regulator[1] / 2, 0]) cube([regulator[0], regulator[1], power_pcb_t]);
    translate([4, 0, power_pcb_t + (regulator_h - power_pcb_t) / 2])
      cube([7, 7, regulator_h - power_pcb_t], center = true);
    translate([-(regulator[0] / 2 - bulk_cap[0] / 2 - 1), 0, power_pcb_t])
      cylinder(d = bulk_cap[0], h = bulk_cap[1]);
  }
}

// Button module stand-in, in frame coordinates.
module keypad_dummy() {
  translate([keypad_x - keypad_w / 2, pcb_back_y, keypad_z0]) cube([keypad_w, keypad_pcb_t, keypad_h]);
  for (k = key_offsets) translate([keypad_x + k, pcb_front_y, key_z]) {
    translate([-switch_body / 2, 0, -switch_body / 2])
      cube([switch_body, switch_base_h, switch_body]);
    rotate([-90, 0, 0]) cylinder(d = key_hole_d - 0.7, h = switch_h);
  }
}

module assembly(gap) {
  color("#333") frame();
  color("#a33") keypad_dummy();
  color("white") translate([0, 0, gap]) panel_dummy();
  translate([0, 0, z_plate + 2 * gap]) {
    color("#c96") plate();
    color("#a33") board_dummies();
    color("#a33") battery_dummy();
    color("#a33") power_dummy();
  }
  translate([0, 0, z_lid + 3 * gap]) color("#555", 0.8) lid();
}

module place(z) {
  if (placed) translate([0, 0, z]) children();
  else children();
}

if (part == "frame") frame();
else if (part == "plate") place(z_plate) plate();
else if (part == "lid") place(z_lid) lid();
else if (part == "battery") place(z_plate) battery_dummy();
else if (part == "power") place(z_plate) power_dummy();
else if (part == "foot") foot();
else if (part == "panel") panel_dummy();
else if (part == "boards") place(z_plate) board_dummies();
else if (part == "keypad") keypad_dummy();
else assembly(part == "exploded" ? 25 : 0);
