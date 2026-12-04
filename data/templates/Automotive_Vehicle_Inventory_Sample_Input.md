# Automotive Vehicle Inventory — Completed Sample Input
Example only for the Automotive industry. Use as a reference. Not mandatory.

## 1. Business overview
Automotive finished-vehicle distribution across plants, compounds, ports, markets and retailers.

## 2. Business objectives
Improve inventory visibility across the distribution network.
Predict delivery delays and support better allocation decisions.

## 3. Business problem
The business currently has limited visibility of vehicle inventory across manufacturing plants,
logistics compounds, ports and retailers. Vehicles can take a long time to move from plant to
compound and then to retailers. Planners need better visibility to reduce delays and avoid excess stock.

## 4. Business processes
1. Manufacture vehicle at plant.
2. Hold vehicle at compound.
3. Move vehicle through port where required.
4. Allocate vehicle to a market.
5. Deliver vehicle to retailer.
6. Confirm receipt and update inventory position.

## 5. Business domains and sub-domains
Domain: Vehicle — identity and configuration.
Domain: Logistics — movement, transportation and delivery.
Domain: Inventory — stock visibility and allocation.
Domain: Commercial — markets and retailers.

## 6. Business entities and definitions
Vehicle — a finished vehicle tracked through the distribution journey.
Plant — a manufacturing location where vehicles are produced.
Compound — a storage yard or holding area for vehicles.
Port — a port location used in vehicle shipping.
Market — a sales market or region for allocation.
Retailer — a retail outlet that receives vehicles.
InventoryPosition — stock held at a location.

## 7. Entity attributes
Vehicle: VIN (required), model (optional), currentLocation (optional).
Plant: plantCode (required), country (optional).
Compound: compoundCode (required).
Market: marketCode (required), region (optional).
Retailer: retailerCode (required).

## 8. Relationships between entities
Plant produces Vehicle.
Vehicle storedAt Compound.
Vehicle movesThrough Port.
Vehicle allocatedTo Market.
Retailer receives Vehicle.
Vehicle heldAs InventoryPosition.

## 9. Business rules
A vehicle should not be delivered to a retailer until it is allocated to a market.
Allocation changes must keep a history when a vehicle is redirected.

## 10. Lifecycle states and events
Vehicle stages: Manufactured → InCompound → InTransit → AtPort → AtRetailer.
Events: Released, Shipped, Arrived, Allocated, Delivered.

## 11. Business roles and ownership
Manufacturing Operations owns plant release.
Logistics Planning owns movement and compound holding.
Commercial Planning owns market allocation.

## 12. Source systems and data information
Plant release extract (CSV).
Logistics movement events (JSON).
Retailer receipt confirmations (Excel).

## 13. Open questions and assumptions
Assumption: VIN is the unique vehicle identifier throughout the journey (unconfirmed).
Open: Can one vehicle be allocated to multiple markets during its lifecycle?

## 14. Business approval
Approver: [Business Owner]  Role: [Inventory Process Owner]  Date: [pending]
