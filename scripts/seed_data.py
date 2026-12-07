from decimal import Decimal

from sqlalchemy import select

from app.db.database import SessionLocal
from app.models.insurance_plan import InsurancePlan
from app.models.plan_addon import PlanAddon


PLANS = [
    {
        "plan_name": "Care Basic",
        "description": "Affordable basic health insurance plan",
        "base_premium_5l": Decimal("5600.00"),
        "base_premium_10l": Decimal("8200.00"),
        "base_premium_20l": Decimal("11400.00"),
    },
    {
        "plan_name": "Care Plus",
        "description": "Enhanced health insurance coverage",
        "base_premium_5l": Decimal("7400.00"),
        "base_premium_10l": Decimal("10600.00"),
        "base_premium_20l": Decimal("14800.00"),
    },
    {
        "plan_name": "Family Shield",
        "description": "Comprehensive family health insurance",
        "base_premium_5l": Decimal("8300.00"),
        "base_premium_10l": Decimal("11800.00"),
        "base_premium_20l": Decimal("16500.00"),
    },
    {
        "plan_name": "Premier Health",
        "description": "Premium health insurance coverage",
        "base_premium_5l": None,
        "base_premium_10l": Decimal("15400.00"),
        "base_premium_20l": Decimal("21600.00"),
    },
]

ADDONS = [
    {
        "addon_name": "Critical Illness",
        "annual_price": Decimal("2300.00"),
        "description": "Additional coverage for critical illnesses",
    },
    {
        "addon_name": "Personal Accident",
        "annual_price": Decimal("650.00"),
        "description": "Additional personal accident coverage",
    },
    {
        "addon_name": "OPD",
        "annual_price": Decimal("1400.00"),
        "description": "Outpatient department coverage",
    },
]


def seed_database():
    db = SessionLocal()

    try:
        for plan_data in PLANS:
            statement = select(InsurancePlan).where(
                InsurancePlan.plan_name == plan_data["plan_name"]
            )
            plan = db.scalar(statement)

            if plan is None:
                plan = InsurancePlan(**plan_data)
                db.add(plan)
                db.flush()
                print(f"Created plan: {plan.plan_name}")
            else:
                for field, value in plan_data.items():
                    setattr(plan, field, value)
                print(f"Updated plan: {plan.plan_name}")

            for addon_data in ADDONS:
                addon_statement = select(PlanAddon).where(
                    PlanAddon.plan_id == plan.id,
                    PlanAddon.addon_name == addon_data["addon_name"],
                )

                addon = db.scalar(addon_statement)

                if addon is None:
                    addon = PlanAddon(
                        plan_id=plan.id,
                        **addon_data,
                    )
                    db.add(addon)
                else:
                    for field, value in addon_data.items():
                        setattr(addon, field, value)

        db.commit()

        print("\nSeed data inserted successfully!")
        print("Insurance plans:", len(PLANS))
        print("Add-on definitions per plan:", len(ADDONS))
        print("Total plan-add-on records:", len(PLANS) * len(ADDONS))

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
