# Design decisions

## M1 — Temporary metadata API

| Decision | Reason | Cost or alternative |
| --- | --- | --- |
| Group document operations in an APIRouter | One prefix and one place to register the routes | A separate service or repository layer has little work to do yet |
| Use separate Pydantic request and response models | Clients supply only a filename and count. The server owns identity and creation time | Inheritance shares validation rules, so revisit it if the two formats diverge |
| Key records by UUIDv4 | Identical filenames can coexist and IDs need no shared counter | IDs take more space than integers |
| Use a process-local dictionary and a short thread lock | Supports average constant-time key lookup and protects iteration during writes | No durability, transactions or coordination between workers |
| Return a bare Response for deletion | Makes the empty 204 body explicit | The handler must set the actual status on that response |
| Replace the dictionary for each API test | Exercises the real handlers while isolating records | The fixture depends on the storage implementation |

See the [milestone review](milestone_notes/milestone1.md) for verification.
