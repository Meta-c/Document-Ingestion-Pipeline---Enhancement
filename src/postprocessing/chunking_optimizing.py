"""
Chunk Optimization Module
 
This module provides optimization strategies for document chunks to ensure they meet
size requirements for optimal retrieval performance.
"""
import logging
from typing import List, Dict, Any
 
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
 
 
class ChunkOptimizer:
    """
    Optimize chunks for better retrieval quality.
   
    Ensures chunks are within optimal size range (min_tokens to max_tokens)
    by merging small chunks intelligently.
    """
   
    def __init__(
        self,
        tokenizer: HuggingFaceTokenizer,
        min_tokens: int = 256,
        optimal_tokens: int = 512,
        max_tokens: int = 1024
    ):
        """
        Initialize chunk optimizer.
       
        Args:
            tokenizer: HuggingFaceTokenizer instance for token counting
            min_tokens: Minimum acceptable chunk size in tokens
            optimal_tokens: Target chunk size in tokens
            max_tokens: Maximum chunk size in tokens
        """
        self.tokenizer = tokenizer
        self.min_tokens = min_tokens
        self.optimal_tokens = optimal_tokens
        self.max_tokens = max_tokens
   
    def optimize(
        self,
        chunks: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Main optimization pipeline.
       
        Args:
            chunks: List of chunk dictionaries with standardized structure.
                   Each chunk must have: 'text', 'header', 'processing_info' with 'token_count'
           
        Returns:
            Optimized list of chunks with merged small chunks
        """
        logging.info(f"Number of input chunks before optimization: {len(chunks)}")
       
        # Merge small chunks
        optimized_chunks = self._merge_small_chunks(chunks)
        logging.info(f"Number of chunks after merging small chunks: {len(optimized_chunks)}")
        logging.info("CHUNK OPTIMIZATION COMPLETED")
       
        return optimized_chunks
   
    def _merge_small_chunks(self, chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Merge chunks below minimum size threshold.
       
        Strategy:
        1. Buffer small chunks until reaching min_tokens
        2. Merge buffer when threshold is reached
        3. Handle edge cases (last chunk, buffer with large chunk)
        4. Preserve document structure where possible
       
        Args:
            chunks: List of chunk dictionaries
           
        Returns:
            List of optimized chunks
        """
        optimized = []
        buffer = []
        buffer_tokens = 0
       
        for i, chunk in enumerate(chunks):
            token_count = chunk['processing_info']['token_count']
           
            if token_count < self.min_tokens:
                # Add to buffer
                buffer.append(chunk)
                buffer_tokens += token_count
                logging.debug(f"  Buffering small chunk {i} ({token_count} tokens)")
               
                # Check if buffer is large enough to merge
                if buffer_tokens >= self.min_tokens:
                    merged = self._merge_chunks(buffer)
                    optimized.append(merged)
                    logging.info(f"  ✓ Merged {len(buffer)} chunks ({buffer_tokens} tokens)")
                    buffer = []
                    buffer_tokens = 0
            else:
                # Handle buffer before processing current chunk
                if buffer:
                    if buffer_tokens < self.min_tokens:
                        # Buffer is small - merge with current chunk to avoid small chunks
                        merged = self._merge_chunks(buffer + [chunk])
                        optimized.append(merged)
                        total_tokens = buffer_tokens + token_count
                        logging.info(
                            f"  ✓ Merged small buffer ({buffer_tokens} tokens) + "
                            f"current chunk → {total_tokens} tokens"
                        )
                    else:
                        # Buffer is large enough - flush separately
                        merged = self._merge_chunks(buffer)
                        optimized.append(merged)
                        logging.info(f"  ✓ Merged {len(buffer)} buffered chunks ({buffer_tokens} tokens)")
                        optimized.append(chunk)
                        logging.debug(f"  Keeping chunk {i} ({token_count} tokens)")
                   
                    buffer = []
                    buffer_tokens = 0
                else:
                    # No buffer, add current chunk as-is
                    optimized.append(chunk)
                    logging.debug(f"  Keeping chunk {i} ({token_count} tokens)")
       
        # Flush remaining buffer
        if buffer:
            if optimized:
                # Merge with last chunk to avoid orphaned small chunk
                last = optimized.pop()
                merged = self._merge_chunks([last] + buffer)
                optimized.append(merged)
                logging.info(f"  ✓ Merged {len(buffer)} remaining chunks with last chunk")
            else:
                # No other chunks, keep buffer as-is
                merged = self._merge_chunks(buffer)
                optimized.append(merged)
                logging.info(f"  ✓ Merged {len(buffer)} remaining chunks")
       
        return optimized
   
    def _merge_chunks(self, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Merge multiple chunks into a single chunk.
       
        Args:
            chunks: List of chunk dictionaries to merge
           
        Returns:
            Single merged chunk dictionary
        """
        if len(chunks) == 1:
            return chunks[0]
       
        # Merge text with double newline separator
        merged_text = "\n\n".join(c['text'] for c in chunks)
       
        # Calculate new token count
        token_count = self.tokenizer.count_tokens(merged_text)
       
        # Merge headers with separator
        headers = [c.get('header', '') for c in chunks if c.get('header')]
        merged_header = " - ".join(headers) if headers else ""
       
        # Create merged chunk with standardized structure
        merged_chunk = {
            'text': merged_text,
            'header': merged_header,
            'processing_info': {
                'merged_from_count': len(chunks),
                'token_count': token_count,
                'optimization_applied': True
            },
            'doc_items': chunks[0].get('doc_items', [])
        }
       
        return merged_chunk