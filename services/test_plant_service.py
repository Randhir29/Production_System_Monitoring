# import asyncio
# from datetime import time

# import db.models  # noqa: F401
# from core.security import decrypt_password, encrypt_password
# from db.session import AsyncSessionLocal
# from schemas.plant import PlantCreate, PlantUpdate
# from services.plant import PlantService

# db = AsyncSessionLocal()

# try:
#     service = PlantService(
#         db=db,
#         encrypt_password=encrypt_password,
#     )

#     create_payload = PlantCreate(
#         location_id="TEST-PLANT-001",
#         plant_name="Test Plant",
#         host="127.0.0.1",
#         port=5432,
#         username="test_user",
#         db_type="POSTGRESQL",
#         db_name="test_db",
#         password="InitialSecret123!",
#         day_end_cutoff=time(6, 0),
#     )

#     plant = await service.create(create_payload)

#     print("Created Plant ID:", plant.id)
#     print("Stored encrypted password:", plant.encrypted_password)
#     print(
#         "Stored password is plaintext:",
#         plant.encrypted_password == create_payload.password,
#     )

#     decrypted_password = decrypt_password(
#         plant.encrypted_password
#     )

#     print(
#         "Decrypted password matches:",
#         decrypted_password == create_payload.password,
#     )

#     update_payload = PlantUpdate(
#         password="UpdatedSecret456!",
#     )

#     updated_plant = await service.update(
#         plant_id=plant.id,
#         payload=update_payload,
#     )

#     print(
#         "Password changed:",
#         updated_plant.encrypted_password
#         != plant.encrypted_password,
#     )

#     updated_decrypted_password = decrypt_password(
#         updated_plant.encrypted_password
#     )

#     print(
#         "Updated password matches:",
#         updated_decrypted_password == "UpdatedSecret456!",
#     )

#     # Cleanup test record.
#     await db.delete(updated_plant)
#     await db.commit()

# finally:
#     db.close()