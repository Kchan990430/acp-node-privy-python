# virtuals_acp/privy_relay.py
"""
Privy transaction relay for client-signed authorization signatures.
This module handles relaying transactions signed by the client to Privy's API,
enabling gas sponsorship without exposing private keys to the backend.
"""

import base64
from typing import Dict, Any, Optional
import requests
import json
import hashlib
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.backends import default_backend
from dataclasses import dataclass


def generate_privy_authorization_signature(
    private_key_base64: str,
    method: str,
    url: str,
    body: Dict[str, Any],
    headers: Dict[str, str]
) -> str:
    """
    Generate Privy authorization signature following their official example.
    """
    # Remove wallet-auth: prefix if present
    clean_key = private_key_base64.replace('wallet-auth:', '')
    
    # Create the payload to sign (following Privy's example exactly)
    payload = {
        "version": 1,
        "method": method,
        "url": url,
        "body": body,
        "headers": headers
    }
    
    # JSON canonicalize (Python's json.dumps with sort_keys=True)
    serialized_payload = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    print(f"🔏 Backend signing payload: {serialized_payload}")
    print(f"🔏 Backend payload keys: {list(payload.keys())}")
    print(f"🔏 Backend body keys: {list(payload['body'].keys())}")
    
    # Convert private key to PEM format
    private_key_pem = f"-----BEGIN PRIVATE KEY-----\n{clean_key}\n-----END PRIVATE KEY-----"
    
    try:
        # Load the private key
        private_key = serialization.load_pem_private_key(
            private_key_pem.encode(),
            password=None,
            backend=default_backend()
        )
        
        # Sign the serialized payload
        signature = private_key.sign(
            serialized_payload.encode(),
            ec.ECDSA(hashes.SHA256())
        )
        
        # Convert to base64
        signature_b64 = base64.b64encode(signature).decode()
        print(f"✅ Generated signature (Python): {signature_b64[:30]}...")
        
        return signature_b64
        
    except Exception as e:
        print(f"❌ Error generating signature: {e}")
        raise Exception(f"Failed to generate signature: {e}")


@dataclass
class PrivyRelayConfig:
    """Configuration for Privy relay"""
    app_id: str
    app_secret: str
    api_url: str = "https://api.privy.io"


class PrivyRelay:
    """
    Relay client-signed transactions to Privy.
    
    This class acts as a simple relay that forwards client-generated
    authorization signatures to Privy's API along with app credentials.
    No private keys are handled by this class.
    """
    
    def __init__(self, app_id: str, app_secret: str, api_url: str = "https://api.privy.io"):
        """
        Initialize Privy relay with app credentials.
        
        Args:
            app_id: Privy application ID
            app_secret: Privy application secret
            api_url: Privy API base URL
        """
        self.app_id = app_id
        self.app_secret = app_secret
        self.api_url = api_url
        self.session = requests.Session()
        
        # Set up basic auth
        auth_string = base64.b64encode(f"{app_id}:{app_secret}".encode()).decode()
        self.session.headers.update({
            "Authorization": f"Basic {auth_string}",
            "Content-Type": "application/json",
            "privy-app-id": app_id
        })
    
    def relay_transaction(
        self,
        wallet_id: str,
        authorization_signature: str,
        transaction_data: Dict[str, Any],
        chain_id: int = 84532,
        sponsor: bool = True,
        private_key_base64: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Relay a client-signed transaction to Privy.
        
        Args:
            wallet_id: The wallet ID to send transaction from
            authorization_signature: Client-generated authorization signature
            transaction_data: Transaction parameters (to, data, value, etc.)
            chain_id: Chain ID (default: 84532 for Base Sepolia)
            sponsor: Whether to enable gas sponsorship (default: True)
        
        Returns:
            Response from Privy API including transaction hash
        
        Raises:
            Exception: If the relay request fails
        """
        # Construct request body first (following Privy's official example)
        body = {
            "method": "eth_sendTransaction",
            "caip2": f"eip155:{chain_id}",
            "chain_type": "ethereum",
            "sponsor": sponsor,
            "params": {
                "transaction": transaction_data
            }
        }
        
        # Generate signature if private key is provided, otherwise use the one passed
        if private_key_base64 and not authorization_signature:
            print("🔐 Generating signature in Python backend...")
            # Use only the headers that will actually be sent to Privy
            signature_headers = {
                "privy-app-id": self.app_id
            }
            
            authorization_signature = generate_privy_authorization_signature(
                private_key_base64=private_key_base64,
                method="POST",
                url=f"{self.api_url}/v1/wallets/{wallet_id}/rpc",
                body=body,
                headers=signature_headers
            )
        elif authorization_signature:
            print("🌐 Using frontend-generated signature...")
        else:
            raise ValueError("Either private_key_base64 or authorization_signature must be provided")
        
        # Update headers with authorization signature
        headers = {
            **self.session.headers,
            "privy-authorization-signature": authorization_signature
        }
        
        # Send request to Privy
        try:
            print(f"🔍 Sending to Privy API: {self.api_url}/v1/wallets/{wallet_id}/rpc")
            print(f"   App ID: {self.app_id}")
            print(f"   Wallet ID: {wallet_id}")
            print(f"   Chain: eip155:{chain_id}")
            print(f"   Sponsor: {sponsor}")
            
            # Log the full request for debugging
            import json
            print(f"📋 Full App ID: {self.app_id}")
            print(f"📋 Request headers: {json.dumps({k: v[:20] + '...' if len(v) > 20 else v for k, v in headers.items()}, indent=2)}")
            print(f"📋 Request body: {json.dumps(body, indent=2)}")
            
            response = self.session.post(
                f"{self.api_url}/v1/wallets/{wallet_id}/rpc",
                headers=headers,
                json=body
            )
            
            print(f"📋 Response status: {response.status_code}")
            print(f"📋 Response: {response.text[:500] if response.text else 'No response body'}")
            
            response.raise_for_status()
            
            result = response.json()
            
            # Extract transaction hash from response
            # Privy can return different response formats
            if "result" in result:
                # Standard JSON-RPC format
                return {
                    "success": True,
                    "hash": result["result"],
                    "sponsored": sponsor
                }
            elif "data" in result and "hash" in result["data"]:
                # Privy's REST API format
                return {
                    "success": True,
                    "hash": result["data"]["hash"],
                    "sponsored": result.get("sponsored", sponsor),
                    "transaction_id": result["data"].get("transaction_id")
                }
            else:
                raise Exception(f"Unexpected response format: {result}")
                
        except requests.exceptions.RequestException as e:
            error_msg = f"Failed to relay transaction: {str(e)}"
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_data = e.response.json()
                    error_detail = error_data.get('error', {})
                    if isinstance(error_detail, dict):
                        error_msg = f"Privy API error: {error_detail.get('message', str(e))}"
                    else:
                        error_msg = f"Privy API error: {error_detail}"
                    
                    # Add helpful context for common errors
                    if "Invalid Privy app id" in str(error_detail):
                        error_msg += f"\n💡 The wallet ID '{wallet_id}' is not a valid Privy wallet. Privy wallets must be created through the Privy system."
                    elif "missing_or_invalid_privy_app_id" in str(error_detail):
                        error_msg += f"\n💡 Check that your Privy app ID and secret are correct."
                    elif "No valid authorization signatures" in str(error_detail):
                        error_msg += f"\n💡 The authorization signature doesn't match any registered session signer on wallet '{wallet_id}'."
                        error_msg += f"\n   1. Ensure you've added a session signer to the wallet"
                        error_msg += f"\n   2. Use the same private key that was registered as the session signer"
                        error_msg += f"\n   3. The signature was: {authorization_signature[:30]}..."
                except:
                    error_msg = f"Privy API error: {e.response.text}"
            raise Exception(error_msg)
    
    def relay_rpc_call(
        self,
        wallet_id: str,
        authorization_signature: str,
        method: str,
        params: Any,
        chain_id: int = 84532
    ) -> Dict[str, Any]:
        """
        Relay a generic RPC call to Privy.
        
        Args:
            wallet_id: The wallet ID
            authorization_signature: Client-generated authorization signature
            method: RPC method name
            params: RPC parameters
            chain_id: Chain ID
        
        Returns:
            Response from Privy API
        """
        headers = {
            **self.session.headers,
            "privy-authorization-signature": authorization_signature
        }
        
        body = {
            "method": method,
            "caip2": f"eip155:{chain_id}",
            "params": params
        }
        
        try:
            response = self.session.post(
                f"{self.api_url}/v1/wallets/{wallet_id}/rpc",
                headers=headers,
                json=body
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            raise Exception(f"RPC call failed: {str(e)}")
    
    def get_wallet_info(self, wallet_id: str) -> Dict[str, Any]:
        """
        Get wallet information (no authorization signature needed).
        
        Args:
            wallet_id: The wallet ID
        
        Returns:
            Wallet information
        """
        try:
            response = self.session.get(f"{self.api_url}/v1/wallets/{wallet_id}")
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            raise Exception(f"Failed to get wallet info: {str(e)}")