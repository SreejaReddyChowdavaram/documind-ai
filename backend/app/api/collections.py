import uuid

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, SessionDep
from app.db.models import Collection
from app.schemas import CollectionIn, CollectionOut, DocumentIdsIn
from app.services import documents

router = APIRouter(prefix="/collections", tags=["collections"])


@router.get("", response_model=list[CollectionOut])
def list_collections(user: CurrentUser, session: SessionDep) -> list[Collection]:
    query = (
        select(Collection).options(selectinload(Collection.documents)).where(Collection.user_id == user.id)
    )
    return list(session.scalars(query.order_by(Collection.name)))


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CollectionOut)
def create_collection(data: CollectionIn, user: CurrentUser, session: SessionDep) -> Collection:
    return documents.save_collection(session, Collection(user_id=user.id, **data.model_dump()))


@router.get("/{collection_id}", response_model=CollectionOut)
def get_collection(collection_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Collection:
    return documents.get_collection(session, user.id, collection_id)


@router.put("/{collection_id}", response_model=CollectionOut)
def update_collection(
    collection_id: uuid.UUID, data: CollectionIn, user: CurrentUser, session: SessionDep
) -> Collection:
    collection = documents.get_collection(session, user.id, collection_id)
    collection.name, collection.description = data.name, data.description
    return documents.save_collection(session, collection)


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collection(collection_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Deletes the grouping only. The documents stay in the library."""
    session.delete(documents.get_collection(session, user.id, collection_id))


@router.post("/{collection_id}/documents", response_model=CollectionOut)
def add_documents(
    collection_id: uuid.UUID, data: DocumentIdsIn, user: CurrentUser, session: SessionDep
) -> Collection:
    collection = documents.get_collection(session, user.id, collection_id)
    documents.add_to_collection(session, collection, data.document_ids)
    return collection


@router.delete("/{collection_id}/documents/{document_id}", response_model=CollectionOut)
def remove_document(
    collection_id: uuid.UUID, document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Collection:
    collection = documents.get_collection(session, user.id, collection_id)
    collection.documents = [d for d in collection.documents if d.id != document_id]
    session.flush()
    return collection
