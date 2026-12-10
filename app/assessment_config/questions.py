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

QUESTIONS: dict[str, list[dict]] = {
    "water": [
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
            "label": "Manual cooking method available (camp stove, BBQ, wood stove)",
            "input_type": "checkbox",
            "default": False,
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
            "key": "power_solar_panels",
            "label": "Solar panels installed",
            "input_type": "checkbox",
            "default": False,
        },
    ],
    "heat": [
        {
            "key": "heat_grid_independent",
            "label": "Heating source works without grid power (wood stove, gas fireplace, propane)",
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
            "label": "Days of pet food currently on hand (0 if no pets)",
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
        {
            "key": "misc_documents_backed_up",
            "label": "Critical documents backed up (digital copy or physical copy offsite)",
            "input_type": "checkbox",
            "default": False,
        },
    ],
}

SCORING_THRESHOLDS: dict[str, dict] = {
    "water": {
        "litres_per_person_per_day": 4.0,
        "target_days": 18,
    },
    "food": {
        "target_days": 14,
    },
    "power": {
        "min_wh_battery": 1000,
        "min_w_generator": 1500,
    },
    "heat": {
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
        "pet_food_points": 25,
        "vehicle_fuel_points": 25,
        "cash_points": 25,
        "documents_points": 25,
        "pet_food_target_days": 7,
        "vehicle_fuel_min_pct": 50,
    },
}

LIFE_SAFETY_CATEGORIES: set[str] = {"water", "heat", "medications"}
