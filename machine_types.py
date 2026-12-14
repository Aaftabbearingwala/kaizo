# machine_types.py - ready-made list of machine types for the "Add a machine" form.
# Each entry: (type name, suggested days between services).
# The suggested days are a simple starting point; owners can change them.
# Sources: common Indian MSME factory machines + what Luna Technologies (Navi Mumbai)
# sells/integrates (welding robots, SCARA/6-axis robots, cobots, actuators, pneumatics, motors).

OTHER = "Other (type it below)"

CATEGORIES: dict[str, list[tuple[str, int]]] = {
    "🤖 Robots & automation": [
        ("Welding robot (6-axis / MIG)", 90),
        ("Robot arm (6-axis)", 180),
        ("SCARA robot", 180),
        ("Cobot (collaborative robot)", 180),
        ("Laser welding machine", 90),
        ("Laser cutting / engraving machine", 90),
        ("Linear actuator", 180),
        ("Gantry / pick-and-place", 180),
        ("Glue dispensing machine", 60),
        ("Pneumatic system (cylinders, valves)", 90),
        ("Control panel / PLC", 180),
        ("Conveyor", 60),
    ],
    "⚙️ Machine tools": [
        ("Lathe", 90),
        ("CNC lathe / turning centre", 90),
        ("CNC machining centre (VMC/HMC)", 90),
        ("Milling machine", 90),
        ("Drilling machine", 90),
        ("Grinding machine", 60),
        ("Shaper / slotting machine", 90),
        ("EDM / wire-cut", 90),
        ("Saw / cutting machine", 60),
        ("Bending machine", 90),
    ],
    "🔨 Presses & forming": [
        ("Power press", 60),
        ("Hydraulic press", 60),
        ("Shearing machine", 90),
        ("Punching machine", 60),
        ("Injection moulding machine", 60),
    ],
    "🔥 Welding": [
        ("Arc welding machine", 90),
        ("MIG / TIG welding machine", 90),
        ("Spot welding machine", 90),
    ],
    "🏭 Utilities": [
        ("Air compressor", 30),
        ("Generator (DG set)", 30),
        ("Chiller", 90),
        ("Cooling tower", 90),
        ("Boiler", 30),
        ("Pump", 90),
        ("Electric motor", 180),
        ("Gearbox", 180),
        ("Transformer", 180),
        ("Electrical panel", 180),
    ],
    "🏗️ Material handling": [
        ("Forklift", 30),
        ("Hoist / crane", 90),
        ("Pallet truck", 90),
    ],
    "📦 Packaging & process": [
        ("Packaging machine", 60),
        ("Sealing machine", 60),
        ("Mixer", 90),
        ("Oven / furnace", 90),
        ("Weaving loom", 60),
    ],
}

# Flat list for a dropdown: "Lathe  ·  ⚙️ Machine tools"
OPTIONS: list[str] = []
DAYS: dict[str, int] = {}
TYPE_NAME: dict[str, str] = {}
for _cat, _items in CATEGORIES.items():
    for _name, _days in _items:
        label = f"{_name}  ·  {_cat}"
        OPTIONS.append(label)
        DAYS[label] = _days
        TYPE_NAME[label] = _name
OPTIONS.append(OTHER)
