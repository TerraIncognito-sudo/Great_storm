"""
Question definitions, scoring thresholds, and wizard step ordering.
This is data only — no business logic.
"""

CATEGORIES: list[str] = [
    "water",
    "food",
    "power",
    "heat",
    "communication",
    "first_aid",
    "medications",
    "misc",
]

CATEGORY_LABELS: dict[str, str] = {
    "water": "Water Supply",
    "food": "Food Supply",
    "power": "Power Backup",
    "heat": "Heat & Warmth",
    "communication": "Communication",
    "first_aid": "First Aid",
    "medications": "Medications & Medical Devices",
    "misc": "Pet, Vehicle & Financial Readiness",
}

CATEGORY_SHORT: dict[str, str] = {
    "water": "Water",
    "food": "Food",
    "power": "Power",
    "heat": "Heat",
    "communication": "Comms",
    "first_aid": "First aid",
    "medications": "Medications",
    "misc": "Pets, fuel & cash",
}

CATEGORY_ICONS: dict[str, str] = {
    "water": "◈",
    "food": "▤",
    "power": "ϟ",
    "heat": "❄",
    "communication": "◉",
    "first_aid": "✚",
    "medications": "⬡",
    "misc": "◆",
}

CATEGORY_TIPS: dict[str, str] = {
    "water": "Plan on about 4 litres per person per day. Pets count as half a person here. "
    "On a well? The pump stops when the power does — unless you can run it on backup power, "
    "in which case you're covered.",
    "food": "Pick shelf-stable food that needs little or no cooking. A stove is only as good "
    "as its fuel, so keep canisters or propane on hand. A camp stove or BBQ must only ever "
    "be used outdoors.",
    "power": "Even a small power station keeps phones, lights and a CPAP running. "
    "A generator is only as good as its fuel: plan for at least a day of runtime. "
    "Natural gas keeps flowing in a power outage. Generators must run outdoors.",
    "heat": "Ice storms often bring several days of cold. A wood stove or propane fireplace "
    "works without power only while you have firewood or propane; a gas fireplace on the gas "
    "line keeps going. A pellet stove or furnace only works if your generator or battery can "
    "run it.",
    "communication": "Cell networks can be overloaded or down. A battery or hand-crank radio "
    "keeps you on emergency broadcasts.",
    "first_aid": "Falls on ice and injuries from clearing debris are common. Keep a kit stocked "
    "and check expiry dates every year or two.",
    "medications": "Pharmacies may be closed or unreachable. Aim for 30 days of essential "
    "medication and a backup plan for powered medical devices.",
    "misc": "Gas stations and ATMs need power too. Keep the tank at least half full "
    "and some small bills at home.",
}

OPTION_LABELS: dict[str, str] = {
    "none": "None",
    "boiling": "Boiling (stove or fire)",
    "filter_straw": "Filter straw",
    "pump_filter": "Pump or gravity filter",
    "tablets": "Purification tablets",
    "gasoline": "Gasoline",
    "diesel": "Diesel",
    "propane": "Propane (tanks)",
    "dual_fuel": "Dual fuel — gasoline and propane",
    "natural_gas": "Natural gas (connected to the house gas line)",
    "camp_stove": "Camp stove (propane or butane canisters)",
    "bbq_propane": "BBQ on a propane tank",
    "charcoal": "Charcoal grill",
    "wood_stove": "Wood stove or fireplace (firewood)",
    "gas_range": "Gas stove top on a natural gas line",
}

QUESTIONS: dict[str, list[dict]] = {
    "water": [
        {
            "key": "water_well",
            "label": "Our water comes from a well with an electric pump",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "water_well_backup",
            "label": "We can run the well pump during an outage "
            "(generator with transfer switch or inlet, or a battery system wired to it)",
            "input_type": "checkbox",
            "show_if": "water_well",
            "default": False,
        },
        {
            "key": "water_litres_stored",
            "label": "Litres of water currently stored",
            "input_type": "number",
            "min": 0,
            "max": 10000,
            "unit": "litres",
            "default": 0,
        },
        {
            "key": "water_filtration_method",
            "label": "Water filtration method available",
            "input_type": "select",
            "options": ["none", "boiling", "filter_straw", "pump_filter", "tablets"],
            "default": "none",
        },
    ],
    "food": [
        {
            "key": "food_days_stored",
            "label": "Days of non-perishable food stored",
            "input_type": "number",
            "min": 0,
            "max": 365,
            "unit": "days",
            "default": 0,
        },
        {
            "key": "food_manual_cooking",
            "label": "A way to cook without power (camp stove, BBQ, wood stove, "
            "or a gas stove top you can light with a match)",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "food_cooking_type",
            "label": "What would you cook on?",
            "input_type": "select",
            "options": ["camp_stove", "bbq_propane", "charcoal", "wood_stove", "gas_range"],
            "show_if": "food_manual_cooking",
            "default": "camp_stove",
        },
        {
            "key": "food_cooking_fuel_days",
            "label": "Days of cooking fuel on hand (canisters, propane, charcoal or firewood). "
            "Roughly: a 1 lb propane canister ≈ 2 days, a full 20 lb BBQ tank ≈ 3 weeks",
            "input_type": "number",
            "min": 0,
            "max": 365,
            "unit": "days",
            "show_if": "food_cooking_type=camp_stove|bbq_propane|charcoal|wood_stove",
            "default": 0,
        },
    ],
    "power": [
        {
            "key": "power_battery_wh",
            "label": "Total battery backup capacity",
            "input_type": "number",
            "min": 0,
            "max": 100000,
            "unit": "Wh",
            "default": 0,
        },
        {
            "key": "power_generator_watts",
            "label": "Generator output (0 if none)",
            "input_type": "number",
            "min": 0,
            "max": 50000,
            "unit": "watts",
            "default": 0,
        },
        {
            "key": "power_generator_fuel",
            "label": "What fuel does your generator run on?",
            "input_type": "select",
            "options": ["gasoline", "diesel", "propane", "dual_fuel", "natural_gas"],
            "show_if": "power_generator_watts>0",
            "default": "gasoline",
        },
        {
            "key": "power_fuel_litres",
            "label": "Gasoline or diesel stored for the generator",
            "input_type": "number",
            "min": 0,
            "max": 2000,
            "unit": "litres",
            "show_if": "power_generator_fuel=gasoline|diesel|dual_fuel",
            "default": 0,
        },
        {
            "key": "power_propane_tanks",
            "label": "Full 20 lb (9 kg) propane tanks on hand (count a 100 lb tank as 5)",
            "input_type": "number",
            "min": 0,
            "max": 200,
            "unit": "tanks",
            "show_if": "power_generator_fuel=propane|dual_fuel",
            "default": 0,
        },
        {
            "key": "power_natural_gas_line",
            "label": "Our home has a natural gas line",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "power_solar_panels",
            "label": "Solar panels installed",
            "input_type": "checkbox",
            "default": False,
        },
    ],
    "heat": [
        {
            "key": "heat_grid_independent",
            "label": "Heating that works without grid power (wood stove, gas fireplace, "
            "propane fireplace or heater)",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "heat_independent_type",
            "label": "What does it burn?",
            "input_type": "select",
            "options": ["wood_stove", "natural_gas", "propane"],
            "show_if": "heat_grid_independent",
            "default": "wood_stove",
        },
        {
            "key": "heat_fuel_days",
            "label": "Days of heating fuel on hand, burning it to keep the house warm. Roughly: "
            "a face cord of firewood ≈ 1–2 weeks, a 20 lb propane tank ≈ under a day "
            "in a fireplace",
            "input_type": "number",
            "min": 0,
            "max": 365,
            "unit": "days",
            "show_if": "heat_independent_type=wood_stove|propane",
            "default": 0,
        },
        {
            "key": "heat_powered_source",
            "label": "Heat source that needs electricity to run (pellet stove, furnace blower, "
            "boiler pump) — it counts if your backup power can run it",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "heat_spare_blankets",
            "label": "Spare blankets or sleeping bags for all household members",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "heat_cold_weather_clothing",
            "label": "Adequate cold-weather clothing for all household members",
            "input_type": "checkbox",
            "default": False,
        },
    ],
    "communication": [
        {
            "key": "comm_battery_radio",
            "label": "Battery or hand-crank radio available",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "comm_phone_power_bank",
            "label": "Power bank for charging phones available",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "comm_phone_days",
            "label": "Days of phone charge available (via power bank)",
            "input_type": "number",
            "min": 0,
            "max": 30,
            "unit": "days",
            "default": 0,
        },
    ],
    "first_aid": [
        {
            "key": "first_aid_kit_present",
            "label": "First aid kit present in home",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "first_aid_cpr_trained",
            "label": "At least one household member CPR trained",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "first_aid_restock_date",
            "label": "Date first aid kit was last restocked (leave blank if unknown)",
            "input_type": "date",
            "default": "",
        },
    ],
    "medications": [
        {
            "key": "medications_required",
            "label": "Any household member requires regular prescription medications",
            "input_type": "checkbox",
            "default": False,
        },
        {
            "key": "medications_days_supply",
            "label": "Days of medication supply currently on hand",
            "show_if": "medications_required",
            "input_type": "number",
            "min": 0,
            "max": 365,
            "unit": "days",
            "default": 0,
        },
        {
            "key": "medications_power_device",
            "label": "Any household member uses a medical device requiring power (CPAP, nebulizer, etc.)",
            "input_type": "checkbox",
            "default": False,
        },
    ],
    "misc": [
        {
            "key": "misc_pet_food_days",
            "label": "Days of pet food currently on hand",
            "requires_pets": True,
            "input_type": "number",
            "min": 0,
            "max": 365,
            "unit": "days",
            "default": 0,
        },
        {
            "key": "misc_vehicle_fuel_pct",
            "label": "Vehicle fuel tank level",
            "input_type": "number",
            "min": 0,
            "max": 100,
            "unit": "%",
            "default": 50,
        },
        {
            "key": "misc_cash_on_hand",
            "label": "Cash on hand",
            "input_type": "number",
            "min": 0,
            "max": 100000,
            "unit": "$",
            "default": 0,
        },
    ],
}

SCORING_THRESHOLDS: dict[str, dict] = {
    "water": {
        "litres_per_person_per_day": 4.0,
        "target_days": 18,
    },
    # Backup power needed to run a plug-in heat source (pellet stove ~100-500 W running,
    # furnace blower ~400-800 W) for a meaningful stretch of an outage.
    "powered_heat": {
        "min_w_generator": 1000,
        "min_wh_battery": 2000,
    },
    # A CPAP or oxygen concentrator needs its own backup: ~500 Wh is a couple of nights of CPAP.
    "medical_device": {
        "min_wh_battery": 500,
        "min_w_generator": 500,
        "no_backup_max_score": 30,
    },
    # Fuel burned by a portable generator running steadily at about half load, per kW of
    # its rated output. Natural gas from the utility line keeps flowing in a power outage.
    "generator_fuel": {
        "gasoline_l_per_kw_h": 0.5,
        "diesel_l_per_kw_h": 0.35,
        "propane_lb_per_kw_h": 0.55,
        "propane_tank_lb": 20,
        "target_hours": 24,
    },
    "food": {
        "target_days": 14,
        # A cooking method only counts with fuel to run it; full credit at a week of fuel.
        "cooking_fuel_target_days": 7,
    },
    "power": {
        "min_wh_battery": 1000,
        "min_w_generator": 1500,
    },
    "heat": {
        # Fuel-burning heat only counts with fuel; full credit at a week of fuel.
        "fuel_target_days": 7,
        "source_points": 60,
        "bedding_points": 40,
    },
    "communication": {
        "radio_points": 50,
        "phone_bank_points": 50,
    },
    "first_aid": {
        "kit_points": 40,
        "cpr_points": 35,
        "restock_points": 25,
        "restock_max_years": 2,
    },
    "medications": {
        "target_days": 30,
    },
    "misc": {
        "pet_food_points": 34,
        "vehicle_fuel_points": 33,
        "cash_points": 33,
        "pet_food_target_days": 7,
        "vehicle_fuel_min_pct": 50,
    },
}

LIFE_SAFETY_CATEGORIES: set[str] = {"water", "heat", "medications"}
