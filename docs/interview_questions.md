# Interview questions

## M1 — FastAPI and REST

Use the [ten questions and answers](milestone_notes/milestone1.md#interview-questions-and-answers)
for self-testing. For a practical follow-up, trace these three requests and name
the first layer that can decide the response.

| Request | Deciding layer | Result |
| --- | --- | --- |
| POST with a string page count | Pydantic request validation | 422 before the handler runs |
| GET with an unknown valid UUID | Handler after dictionary lookup | 404 |
| DELETE with an existing UUID | Handler after removal under the lock | 204 and zero body bytes |
