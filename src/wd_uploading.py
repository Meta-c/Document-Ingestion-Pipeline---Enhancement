"""
IBM Watson Discovery Loader Module

This module provides functionality to interact with IBM Watson Discovery service, including:
- Project and collection management
- Document ingestion and indexing
- Document status monitoring
- Document retrieval

The module handles all aspects of loading documents into Watson Discovery and managing the search index.
"""

import re
import os
import time
import json
import logging
from pathlib import Path
from typing import Tuple, Optional, Dict, Any, List, Union
from ibm_watson import DiscoveryV2, ApiException
from ibm_cloud_sdk_core.authenticators import BearerTokenAuthenticator
from requests.exceptions import ConnectionError, Timeout

from models import DocumentChunk


class DiscoveryLoader:
    """
    A professional interface for IBM Watson Discovery document management.

    This class provides methods to:
    - Create and manage Discovery projects and collections
    - Load documents from directories or memory
    - Build and monitor search indexes
    - Retrieve documents from collections

    Attributes:
        discovery (DiscoveryV2): IBM Watson Discovery service instance
        discovery_project_id (str): Current project ID
        collection_id (str): Current collection ID
    """

    DEFAULT_PROJECT_TYPE = "document_retrieval"
    DEFAULT_LANGUAGE = "en"
    DEFAULT_DOCUMENT_TYPE = "text/plain"
    DEFAULT_OCR_ENABLED = False
    STATUS_CHECK_INTERVAL = 5  # seconds
    MAX_RETRIEVAL_COUNT = 50
    RETRY_DELAY = 2
    MAX_RETRIES = 3

    def __init__(self, discovery_token, discovery_url):
        """
        Initialize the DiscoveryLoader with API credentials.

        Args:
            discovery_token (str): CP4D token for Discovery service
            discovery_url (str): Service URL for Discovery instance

        Raises:
            ApiException: If authentication or service initialization fails
        """
        try:
            authenticator = BearerTokenAuthenticator(discovery_token) #IAMAuthenticator(discovery_api_key)
            self.discovery = DiscoveryV2(
                version="2023-03-31",
                authenticator=authenticator
            )
            self.discovery.set_service_url(discovery_url)
            self.discovery.set_disable_ssl_verification(True)
            
            self.discovery_project_id = None
            self.collection_id = None
            
            logging.info("Successfully initialized Watson Discovery service")

        except ApiException as e:
            logging.error(f"Failed to initialize Discovery service: {str(e)}")
            raise


    def create_project(self, project_name: str, project_type: str = DEFAULT_PROJECT_TYPE) -> str:
        """
        Create or retrieve a Discovery project.

        Args:
            project_name (str): Name of the project to create/find
            project_type (str, optional): Type of project. Defaults to "document_retrieval".

        Returns:
            str: Project ID of the created or existing project

        Raises:
            ApiException: If project creation fails
        """

        try:
            # Check for existing project
            projects = self.discovery.list_projects().get_result()
            self.discovery_project_id = None

            for project in projects['projects']:
                if project['name'] == project_name:
                    self.discovery_project_id = project['project_id']
                    logging.info(f"Using existing Discovery project: {project_name}")
                    break

            # Create new project if not found
            if self.discovery_project_id is None:
                project_creation_result = self.discovery.create_project(
                    name=project_name,
                    type=project_type
                ).get_result()
                self.discovery_project_id = project_creation_result["project_id"]
                logging.info(f"Created new Discovery project: {project_name}")

            logging.debug(f"Discovery project ID: {self.discovery_project_id}")
            return self.discovery_project_id

        except ApiException as e:
            logging.error(f"Failed to create/find Discovery project: {str(e)}")
            raise


    def create_collection(self, collection_name: str, language: str = DEFAULT_LANGUAGE, ocr_enabled: bool = DEFAULT_OCR_ENABLED) -> str:
        """
        Create or retrieve a collection within the current project.

        Args:
            collection_name (str): Name of the collection to create/find
            language (str, optional): Language of the collection. Defaults to "en".

        Returns:
            str: Collection ID of the created or existing collection

        Raises:
            ApiException: If collection creation fails
            RuntimeError: If no project is selected
        """

        if not self.discovery_project_id:
            raise RuntimeError("No project selected. Call create_project() first.")

        try:
            # Check for existing collection
            collections = self.discovery.list_collections(
                project_id=self.discovery_project_id
            ).get_result()
            self.collection_id = None

            for collection in collections['collections']:
                if collection['name'] == collection_name:
                    self.collection_id = collection['collection_id']
                    logging.info(f"Using existing collection: {collection_name}")
                    break

            # Create new collection if not found
            if self.collection_id is None:
                collection_creation_result = self.discovery.create_collection(
                    project_id=self.discovery_project_id,
                    name=collection_name,
                    language=language,
                    ocr_enabled= ocr_enabled
                ).get_result()
                self.collection_id = collection_creation_result["collection_id"]
                logging.info(f"Created new collection: {collection_name}")

            logging.debug(f"Collection ID: {self.collection_id}")
            return self.collection_id

        except ApiException as e:
            logging.error(f"Failed to create/find collection: {str(e)}")
            raise


    def load_documents_from_directory(self, directory: Union[str, Path]) -> List[DocumentChunk]:
        """
        Load PDF documents from a directory into memory.
        Args:
            directory (Union[str, Path]): Path to directory containing PDF files
        Returns:
            List[Dict]: List of document dictionaries with content and metadata
        Raises:
            FileNotFoundError: If directory doesn't exist
        """
        if not os.path.exists(directory):
            raise FileNotFoundError(f"Directory not found: {directory}")

        documents = []
        for filename in os.listdir(directory):
            if filename.endswith(".pdf"):
                file_path = os.path.join(directory, filename)
                try:
                    with open(file_path, 'rb') as file:
                        chunk_obj = DocumentChunk(
                            filename=str(filename),
                            title=os.path.splitext(filename)[0],  # Use filename as title,
                            content=file.read(),
                            location=str(directory)
                        )

                        documents.append(chunk_obj)
                    logging.debug(f"Loaded document: {filename}")
                except IOError as e:
                    logging.warning(f"Failed to load document {filename}: {str(e)}")
                    continue

        logging.info(f"Loaded {len(documents)} documents from {directory}")
        return documents
    
    def _upload_document_with_retry(self, chunk: DocumentChunk, max_retries: Optional[int] = None) -> bool:

        max_retries = max_retries or self.MAX_RETRIES
        for attempt in range(max_retries):
            try:
                    metadata = {
                        "filename": chunk.filename,
                        "location": chunk.location
                    }
                    
                    data = {
                        'filename_std': chunk.metadata["normalized_filename"],
                        'section_name': chunk.title,
                        'text': chunk.content
                    }

                    response = self.discovery.add_document(
                        project_id=self.discovery_project_id,
                        collection_id=self.collection_id,
                        # file= chunk.content.encode('utf-8') if isinstance(chunk.content, str) else chunk.content, #doc['content'],
                        file=json.dumps(data),
                        filename=chunk.filename,
                        metadata=json.dumps(metadata),
                        # file_content_type=data_type
                        file_content_type="application/json"
                    ).get_result()

                    logging.info(f"Added document {chunk.filename} to collection. Status: {response.get('status', 'unknown')}")
                    logging.debug(f"Document response: {json.dumps(response, indent=2)}")

                    return True
            except (ConnectionError, Timeout) as e:
                retry_delay = self.RETRY_DELAY * (2 ** attempt) # Exponential backoff
                logging.warning(f"Connection error uploading {chunk.filename} (attempt {attempt + 1}/{max_retries}): {str(e)}")
                if attempt < max_retries - 1:
                    logging.info(f"Retrying in {retry_delay} seconds...")
                    time.sleep(retry_delay)
                else:
                    logging.error(f"Failed to upload {chunk.filename} after {max_retries} attempts")
                    return False
            except (KeyError, ApiException) as e:
                logging.warning(f"API error uploading {chunk.filename}: {str(e)}")
                return False

            except Exception as e:
                logging.error(f"Unexpected error uploading {chunk.filename}: {str(e)}")
                return False


    
    def build_index(self, project_name: str, collection_name: str, data: Union[str, Path, List[DocumentChunk]], 
                    data_type: str = DEFAULT_DOCUMENT_TYPE, loaded: bool = True) -> Tuple[str, str]:
        """
        Build a search index by loading documents into a collection.

        Args:
            project_name (str): Name of the project to use/create
            collection_name (str): Name of the collection to use/create
            data (Union[str, Path, List[DocumentChunk]]): Either a directory path or list of documents
            data_type (str, optional): MIME type of documents. Defaults to "text/plain".
            loaded (bool, optional): Whether data is pre-loaded. Defaults to False.

        Returns:
            Tuple[str, str]: Project ID and Collection ID

        Raises:
            ValueError: If document loading or indexing fails
        """
        try:
            # Load documents if not already loaded
            if not loaded:
                if not isinstance(data, (str, Path)):
                    raise ValueError("When loaded=False, data must be a directory path")
                documents = self.load_documents_from_directory(data)
            else:
                if not isinstance(data, list):
                    raise ValueError("When loaded=True, data must be a list of documents")
                documents = data

            # Ensure project and collection exist
            self.create_project(project_name)
            self.create_collection(collection_name)

            # Track upload statistics
            total_chunks = len(documents)
            successful_uploads = 0
            failed_uploads = 0

            logging.info("\n" + "="*60)
            logging.info(f"Starting upload of {total_chunks} documents")
            # Process each document
            for idx, chunk in enumerate(documents):
                logging.info(f"Processing document {idx}/{total_chunks}: {chunk.filename}")

                #upload with retry logic
                if self._upload_document_with_retry(chunk):
                    successful_uploads += 1
                else:
                    failed_uploads += 1

            # log statistics 
            logging.info(f"Upload  Complete: {successful_uploads} succeed, {failed_uploads} failed out of {total_chunks} total")

            return self.discovery_project_id, self.collection_id

        except Exception as e:
            logging.error(f"Failed to build index: {str(e)}")
            raise ValueError(f"Index building failed: {str(e)}")
    

    def check_pending_document_status(self, project_id: Optional[str] = None, collection_id: Optional[str] = None, timeout: Optional[int] = None) -> None:
        """
        Monitor and wait for pending documents to be processed.

        Args:
            project_id (str, optional): Project ID to check. Defaults to current project.
            collection_id (str, optional): Collection ID to check. Defaults to current collection.
            timeout (int, optional): Maximum time to wait in seconds. None for no timeout.

        Raises:
            RuntimeError: If no project/collection is selected
        """
        project_id = project_id or self.discovery_project_id
        collection_id = collection_id or self.collection_id

        if not project_id or not collection_id:
            raise RuntimeError("Project and collection must be specified")

        start_time = time.time()
        try:
            while True:
                # Check timeout condition
                if timeout and (time.time() - start_time) > timeout:
                    logging.warning("Document status check timed out")
                    break

                # Get pending documents
                documents_details = self.discovery.list_documents(
                    project_id=project_id,
                    collection_id=collection_id,
                    status=["pending", "processing"]
                ).get_result()

                pending_count = len(documents_details.get("documents", []))
                if pending_count == 0:
                    logging.info("All documents processed successfully")
                    break

                logging.info(f"Waiting for {pending_count} documents to process...")
                time.sleep(self.STATUS_CHECK_INTERVAL)

        except ApiException as e:
            logging.error(f"Error checking document status: {str(e)}")
            raise


    def retrieve_documents(self, project_id: Optional[str] = None, collection_ids: Optional[List[str]] = None, query: str = "",
        count: int = MAX_RETRIEVAL_COUNT) -> List[Dict]:
        """
        Retrieve documents from a collection.

        Args:
            project_id (str, optional): Project ID to query. Defaults to current project.
            collection_ids (List[str], optional): Collection IDs to query. Defaults to current collection.
            query (str, optional): Natural language query string. Defaults to "" (all documents).
            count (int, optional): Maximum number of results. Defaults to 50.

        Returns:
            List[Dict]: List of document results

        Raises:
            RuntimeError: If no project/collection is selected
            ApiException: If query fails
        """
        project_id = project_id or self.discovery_project_id
        collection_ids = collection_ids or [self.collection_id] if self.collection_id else None

        if not project_id or not collection_ids:
            raise RuntimeError("Project and collection must be specified")

        try:
            response = self.discovery.query(
                project_id=project_id,
                collection_ids=collection_ids,
                natural_language_query=query,
                count=count
            ).get_result()

            results = response.get('results', [])
            logging.info(f"Retrieved {len(results)} documents")
            return results

        except ApiException as e:
            logging.error(f"Failed to retrieve documents: {str(e)}")
            raise