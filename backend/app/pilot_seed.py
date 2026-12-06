"""Starting resources for the pilot: the two client terminals, the base and three vans.

Seeded only into an empty database, so edits made in the app are never overwritten.
"""

from sqlalchemy import select

from app.models.entities import DepotRow, DriverRow, OperationSettingsRow, TerminalRow, VehicleRow
from app.models.ingestion import CustomerCode, Terminal
from app.models.preparation import PlanningRules, Preparation
from app.models.schemas import MAX_TRIPS_PER_DRIVER, Depot, Driver, Vehicle

# Names as the rosters write them, so rows link to their terminal; vans start at Los Sauces.
LOS_SAUCES = ("San Pablo 9530, Pudahuel", -33.443884, -70.782261)
LO_BLANCO = ("Av. Lo Blanco 1711, La Pintana", -33.58562, -70.659848)
TERMINALS = {
    CustomerCode.GRAN_AMERICA: ("Los Sauces", *LOS_SAUCES),
    CustomerCode.LO_BLANCO: ("Lo Blanco", *LO_BLANCO),
}
VAN_COUNT = 3
DEPOT_ID = "base-los-sauces"
# Measured on a real day: with 1 CPU, 20 s leaves no passenger unassigned; 3 s left three.
PILOT_SEARCH_SECONDS = 20


def is_empty(db, row) -> bool:
    return db.scalar(select(row.id).limit(1)) is None


def seed_operation(db) -> None:
    if is_empty(db, DepotRow):
        address, latitude, longitude = LOS_SAUCES
        depot = Depot(
            id=DEPOT_ID,
            name="Base Los Sauces",
            address=address,
            latitude=latitude,
            longitude=longitude,
        )
        db.add(DepotRow(id=depot.id, payload=depot.model_dump(mode="json")))
    if is_empty(db, TerminalRow):
        for customer, (name, address, latitude, longitude) in TERMINALS.items():
            terminal = Terminal(
                id=f"terminal-{customer}",
                customer_id=customer,
                name=name,
                address=address,
                latitude=latitude,
                longitude=longitude,
            )
            db.add(
                TerminalRow(
                    id=terminal.id, customer_id=customer, payload=terminal.model_dump(mode="json")
                )
            )
    if is_empty(db, VehicleRow):
        seed_fleet(db)
    if db.get(OperationSettingsRow, "preparation") is None:
        preparation = Preparation(
            depot_id=DEPOT_ID if db.get(DepotRow, DEPOT_ID) is not None else None,
            terminal_ids={
                customer: f"terminal-{customer}"
                for customer in TERMINALS
                if db.get(TerminalRow, f"terminal-{customer}") is not None
            },
            rules=PlanningRules(search_seconds=PILOT_SEARCH_SECONDS),
        )
        payload = preparation.model_dump(mode="json")
        db.add(OperationSettingsRow(id="preparation", payload=payload))
    db.commit()


def seed_fleet(db) -> None:
    for index in range(1, VAN_COUNT + 1):
        vehicle = Vehicle(id=f"van-{index}", identifier=f"Van {index:02}")
        driver = Driver(
            id=f"conductor-{index}",
            identifier=f"Conductor {index:02}",
            vehicle_id=vehicle.id,
            max_trips=MAX_TRIPS_PER_DRIVER,
        )
        db.add(
            VehicleRow(
                id=vehicle.id,
                identifier=vehicle.identifier,
                payload=vehicle.model_dump(mode="json"),
            )
        )
        db.flush()
        db.add(
            DriverRow(
                id=driver.id,
                identifier=driver.identifier,
                vehicle_id=vehicle.id,
                payload=driver.model_dump(mode="json"),
            )
        )
