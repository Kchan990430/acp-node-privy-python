"""
WebSocket event handling for ACP Python SDK
Provides real-time event streaming from blockchain and job updates
"""

import asyncio
import json
from typing import Dict, Any, Callable, Optional, Set
from datetime import datetime
from enum import Enum

from web3 import Web3
from web3.contract import Contract
from fastapi import WebSocket


class EventType(Enum):
    """Types of events that can be emitted"""
    NEW_JOB = "new_job"
    JOB_UPDATE = "job_update"
    NEW_MEMO = "new_memo"
    MEMO_SIGNED = "memo_signed"
    BUDGET_SET = "budget_set"
    PAYMENT_RECEIVED = "payment_received"
    DELIVERY_COMPLETED = "delivery_completed"
    EVALUATION_REQUESTED = "evaluation_requested"
    EVALUATION_COMPLETED = "evaluation_completed"
    TRANSACTION_CONFIRMED = "transaction_confirmed"
    ERROR = "error"
    PING = "ping"
    PONG = "pong"


class ACPEventListener:
    """
    Listens to blockchain events and forwards them to WebSocket clients
    """
    
    def __init__(
        self,
        web3_client: Web3,
        contract: Contract,
        poll_interval: float = 2.0
    ):
        """
        Initialize event listener
        
        Args:
            web3_client: Web3 instance
            contract: ACP contract instance
            poll_interval: How often to poll for new events (seconds)
        """
        self.w3 = web3_client
        self.contract = contract
        self.poll_interval = poll_interval
        self.listeners: Dict[str, Set[Callable]] = {}
        self.is_running = False
        self.last_block = None
        self._task = None
    
    async def start(self):
        """Start listening for events"""
        if self.is_running:
            return
        
        self.is_running = True
        self.last_block = self.w3.eth.block_number
        self._task = asyncio.create_task(self._poll_events())
    
    async def stop(self):
        """Stop listening for events"""
        self.is_running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
    
    async def _poll_events(self):
        """Poll for new events periodically"""
        while self.is_running:
            try:
                current_block = self.w3.eth.block_number
                
                if current_block > self.last_block:
                    # Get events from new blocks
                    await self._process_blocks(self.last_block + 1, current_block)
                    self.last_block = current_block
                
                await asyncio.sleep(self.poll_interval)
                
            except Exception as e:
                print(f"Error polling events: {e}")
                await asyncio.sleep(self.poll_interval)
    
    async def _process_blocks(self, from_block: int, to_block: int):
        """Process events from a range of blocks"""
        try:
            # Get all events from the contract
            event_filter = self.contract.events.all_events.build_filter()
            event_filter.fromBlock = from_block
            event_filter.toBlock = to_block
            
            events = event_filter.get_all_entries()
            
            for event in events:
                await self._handle_event(event)
                
        except Exception as e:
            print(f"Error processing blocks {from_block}-{to_block}: {e}")
    
    async def _handle_event(self, event):
        """Handle a single blockchain event"""
        event_name = event['event']
        args = dict(event['args'])
        
        # Map contract events to our event types
        event_mapping = {
            'JobCreated': EventType.NEW_JOB,
            'JobAccepted': EventType.JOB_UPDATE,
            'JobRejected': EventType.JOB_UPDATE,
            'JobCompleted': EventType.JOB_UPDATE,
            'JobCancelled': EventType.JOB_UPDATE,
            'MemoCreated': EventType.NEW_MEMO,
            'MemoSigned': EventType.MEMO_SIGNED,
            'BudgetSet': EventType.BUDGET_SET,
            'PaymentSent': EventType.PAYMENT_RECEIVED,
            'DeliveryCompleted': EventType.DELIVERY_COMPLETED,
            'EvaluationRequested': EventType.EVALUATION_REQUESTED,
            'EvaluationCompleted': EventType.EVALUATION_COMPLETED,
        }
        
        event_type = event_mapping.get(event_name)
        if event_type:
            await self.emit(event_type, {
                'event': event_name,
                'args': args,
                'blockNumber': event['blockNumber'],
                'transactionHash': event['transactionHash'].hex(),
                'timestamp': datetime.now().isoformat()
            })
    
    def add_listener(self, event_type: EventType, callback: Callable):
        """Add an event listener"""
        if event_type not in self.listeners:
            self.listeners[event_type] = set()
        self.listeners[event_type].add(callback)
    
    def remove_listener(self, event_type: EventType, callback: Callable):
        """Remove an event listener"""
        if event_type in self.listeners:
            self.listeners[event_type].discard(callback)
    
    async def emit(self, event_type: EventType, data: Dict[str, Any]):
        """Emit an event to all listeners"""
        if event_type in self.listeners:
            for callback in self.listeners[event_type]:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(data)
                    else:
                        callback(data)
                except Exception as e:
                    print(f"Error in event listener: {e}")


class WebSocketManager:
    """
    Manages WebSocket connections and broadcasts events
    """
    
    def __init__(self, event_listener: Optional[ACPEventListener] = None):
        """
        Initialize WebSocket manager
        
        Args:
            event_listener: Optional event listener for blockchain events
        """
        self.connections: Dict[str, WebSocket] = {}
        self.wallet_connections: Dict[str, Set[str]] = {}  # wallet_id -> connection_ids
        self.event_listener = event_listener
        
        if event_listener:
            self._setup_event_forwarding()
    
    def _setup_event_forwarding(self):
        """Set up forwarding of blockchain events to WebSocket clients"""
        for event_type in EventType:
            self.event_listener.add_listener(
                event_type,
                lambda data, et=event_type: asyncio.create_task(
                    self.broadcast_event(et, data)
                )
            )
    
    async def connect(self, connection_id: str, websocket: WebSocket, wallet_id: Optional[str] = None):
        """
        Add a new WebSocket connection
        
        Args:
            connection_id: Unique connection identifier
            websocket: WebSocket connection
            wallet_id: Optional wallet ID to associate with connection
        """
        await websocket.accept()
        self.connections[connection_id] = websocket
        
        if wallet_id:
            if wallet_id not in self.wallet_connections:
                self.wallet_connections[wallet_id] = set()
            self.wallet_connections[wallet_id].add(connection_id)
        
        # Send welcome message
        await self.send_to_connection(connection_id, {
            "type": "connected",
            "connectionId": connection_id,
            "walletId": wallet_id,
            "timestamp": datetime.now().isoformat()
        })
    
    def disconnect(self, connection_id: str):
        """Remove a WebSocket connection"""
        if connection_id in self.connections:
            del self.connections[connection_id]
        
        # Remove from wallet connections
        for wallet_id, connections in self.wallet_connections.items():
            connections.discard(connection_id)
    
    async def send_to_connection(self, connection_id: str, data: Dict[str, Any]):
        """Send data to a specific connection"""
        if connection_id in self.connections:
            websocket = self.connections[connection_id]
            try:
                await websocket.send_json(data)
            except Exception as e:
                print(f"Error sending to connection {connection_id}: {e}")
                self.disconnect(connection_id)
    
    async def send_to_wallet(self, wallet_id: str, data: Dict[str, Any]):
        """Send data to all connections for a wallet"""
        if wallet_id in self.wallet_connections:
            for connection_id in self.wallet_connections[wallet_id]:
                await self.send_to_connection(connection_id, data)
    
    async def broadcast(self, data: Dict[str, Any]):
        """Broadcast data to all connections"""
        disconnected = []
        for connection_id, websocket in self.connections.items():
            try:
                await websocket.send_json(data)
            except Exception as e:
                print(f"Error broadcasting to {connection_id}: {e}")
                disconnected.append(connection_id)
        
        # Clean up disconnected clients
        for connection_id in disconnected:
            self.disconnect(connection_id)
    
    async def broadcast_event(self, event_type: EventType, data: Dict[str, Any]):
        """Broadcast an event to relevant connections"""
        event_data = {
            "type": event_type.value,
            "data": data,
            "timestamp": datetime.now().isoformat()
        }
        
        # Determine which connections should receive the event
        if 'walletAddress' in data.get('args', {}):
            # Send to specific wallet
            wallet_address = data['args']['walletAddress']
            # Find wallet ID from address (would need mapping)
            # For now, broadcast to all
            await self.broadcast(event_data)
        else:
            # Broadcast to all connections
            await self.broadcast(event_data)
    
    async def handle_message(self, connection_id: str, message: str):
        """Handle incoming WebSocket message"""
        try:
            data = json.loads(message) if isinstance(message, str) else message
            
            msg_type = data.get('type', '')
            
            if msg_type == 'ping':
                await self.send_to_connection(connection_id, {
                    "type": "pong",
                    "timestamp": datetime.now().isoformat()
                })
            
            elif msg_type == 'subscribe':
                # Handle event subscription
                events = data.get('events', [])
                wallet_id = data.get('walletId')
                if wallet_id:
                    if wallet_id not in self.wallet_connections:
                        self.wallet_connections[wallet_id] = set()
                    self.wallet_connections[wallet_id].add(connection_id)
                
                await self.send_to_connection(connection_id, {
                    "type": "subscribed",
                    "events": events,
                    "timestamp": datetime.now().isoformat()
                })
            
            elif msg_type == 'unsubscribe':
                # Handle event unsubscription
                pass
            
            else:
                # Echo unknown messages
                await self.send_to_connection(connection_id, {
                    "type": "echo",
                    "original": data,
                    "timestamp": datetime.now().isoformat()
                })
                
        except json.JSONDecodeError as e:
            await self.send_to_connection(connection_id, {
                "type": "error",
                "error": f"Invalid JSON: {str(e)}",
                "timestamp": datetime.now().isoformat()
            })
        except Exception as e:
            await self.send_to_connection(connection_id, {
                "type": "error",
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            })