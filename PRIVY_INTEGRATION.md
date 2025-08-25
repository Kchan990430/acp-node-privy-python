# Privy Integration for ACP Python SDK

This document describes the Privy integration that replaces Alchemy for transaction signing and adds gas sponsorship support.

## Overview

The ACP Python SDK now supports Privy as an alternative to Alchemy for:
- **Session Signer**: Server-side transaction signing using Privy wallets
- **Gas Sponsorship**: Sponsored transactions via Pimlico smart accounts
- **Backward Compatibility**: Legacy Alchemy support is maintained

## Key Features

### 1. Privy Session Signer
- Server-side transaction signing with authorization keys
- No need for direct private key exposure in production
- Compatible with Privy's wallet infrastructure

### 2. Gas Sponsorship
- Transactions sponsored via Pimlico paymaster
- Smart account abstraction (ERC-4337)
- Automatic fallback to regular transactions if sponsorship fails

### 3. Flexible Configuration
- Toggle between Alchemy and Privy with a simple flag
- Environment variable support for credentials
- Per-environment configuration (testnet/mainnet)

## Configuration

### Environment Variables

```bash
# Privy Configuration
export PRIVY_APP_ID="your_privy_app_id"
export PRIVY_APP_SECRET="your_privy_app_secret"
export PRIVY_WALLET_ID="your_wallet_id"

# Pimlico Configuration (for gas sponsorship)
export PIMLICO_API_KEY="your_pimlico_api_key"
export ENABLE_GAS_SPONSORSHIP="true"

# Wallet Configuration
export AGENT_WALLET_ADDRESS="0x..."
export WALLET_PRIVATE_KEY="0x..."
export ENTITY_ID="1"
```

### Code Configuration

```python
from virtuals_acp.configs import BASE_SEPOLIA_CONFIG

# Enable Privy
config = BASE_SEPOLIA_CONFIG
config.use_privy = True
config.privy_app_id = "your_app_id"
config.privy_app_secret = "your_app_secret"
config.privy_wallet_id = "your_wallet_id"

# Enable Gas Sponsorship (optional)
config.enable_gas_sponsorship = True
config.pimlico_bundler_url = "https://api.pimlico.io/v2/base-sepolia/rpc?apikey=YOUR_KEY"
config.pimlico_paymaster_url = "https://api.pimlico.io/v2/base-sepolia/rpc?apikey=YOUR_KEY"
```

## Usage Examples

### Basic Usage with Privy

```python
from web3 import Web3
from virtuals_acp.contract_managerV2 import _ACPContractManager
from virtuals_acp.configs import BASE_SEPOLIA_CONFIG

# Configure for Privy
config = BASE_SEPOLIA_CONFIG
config.use_privy = True
config.privy_app_id = os.getenv("PRIVY_APP_ID")
config.privy_app_secret = os.getenv("PRIVY_APP_SECRET")

# Initialize
w3 = Web3(Web3.HTTPProvider(config.rpc_url))
contract_manager = _ACPContractManager(
    web3_client=w3,
    agent_wallet_address="0x...",
    entity_id=1,
    config=config,
    wallet_private_key="0x..."
)

# Create a job (uses Privy for signing)
tx_hash = contract_manager.create_job(
    provider_address="0x...",
    evaluator_address="0x...",
    expired_at=datetime.now() + timedelta(days=7)
)
```

### With Gas Sponsorship

```python
# Enable gas sponsorship
config.enable_gas_sponsorship = True
config.pimlico_bundler_url = f"https://api.pimlico.io/v2/base-sepolia/rpc?apikey={api_key}"
config.pimlico_paymaster_url = f"https://api.pimlico.io/v2/base-sepolia/rpc?apikey={api_key}"

# Transactions will now be sponsored (no gas fees for users)
tx_hash = contract_manager.create_job(...)  # Gas-sponsored transaction
```

## Migration Guide

### From Alchemy to Privy

1. **No Code Changes Required**: Existing code continues to work
2. **Enable Privy**: Set `config.use_privy = True`
3. **Add Credentials**: Provide Privy app credentials
4. **Optional Gas Sponsorship**: Enable for gasless transactions

### Backward Compatibility

The SDK maintains full backward compatibility:
- Default behavior uses Alchemy (no changes needed)
- Set `config.use_privy = False` to explicitly use Alchemy
- All existing methods work with both implementations

## Architecture

### Component Overview

```
contract_managerV2.py
    ├── PrivySessionSigner (privy_session_signer.py)
    │   └── PrivyClient (privy_client.py)
    ├── GasSponsorshipManager (gas_sponsorship.py)
    │   └── SmartAccountClient
    └── AlchemyAccountKit (legacy support)
```

### Transaction Flow

1. **Regular Privy Transaction**:
   - Contract method → Encode data → Privy session signer → Transaction hash

2. **Gas-Sponsored Transaction**:
   - Contract method → Encode data → Gas sponsorship manager
   - → Build user operation → Get paymaster signature
   - → Send via bundler → Transaction hash

3. **Fallback Logic**:
   - Try gas sponsorship (if enabled)
   - Fallback to regular Privy transaction
   - Fallback to Alchemy (if Privy not configured)

## Testing

Run the test script to verify the integration:

```bash
# Set environment variables
export PRIVY_APP_ID="..."
export PRIVY_APP_SECRET="..."
export AGENT_WALLET_ADDRESS="..."
export WALLET_PRIVATE_KEY="..."

# Run tests
python examples/test_privy_integration.py
```

## Troubleshooting

### Common Issues

1. **"Private key is required for backend transactions"**
   - Ensure `WALLET_PRIVATE_KEY` is set correctly

2. **"Privy API error: Invalid app id"**
   - Verify `PRIVY_APP_ID` and `PRIVY_APP_SECRET` are correct

3. **Gas sponsorship fails**
   - Check Pimlico API key and URLs
   - Ensure smart account has funds or paymaster is configured
   - Verify the bundler URL is correct for your chain

4. **Transaction validation fails**
   - For Privy: Check transaction receipt on chain explorer
   - For Alchemy: Verify Alchemy proxy is accessible

## Benefits

### Why Privy?
- **Better Security**: Authorization keys instead of raw private keys
- **Gas Sponsorship**: Users don't need ETH for gas
- **Modern Infrastructure**: Built for account abstraction
- **Flexible**: Works with various wallet types

### Why Keep Alchemy?
- **Backward Compatibility**: No breaking changes
- **Gradual Migration**: Switch when ready
- **Fallback Option**: Use as backup if needed

## Future Enhancements

- [ ] Add support for batch transactions
- [ ] Implement smart account factory
- [ ] Add more paymaster providers
- [ ] Support for multiple session signers
- [ ] Enhanced nonce management
- [ ] Transaction status webhooks

## Support

For issues or questions:
- Check the test examples in `/examples`
- Review the implementation in `/virtuals_acp`
- Refer to Privy documentation: https://docs.privy.io
- Refer to Pimlico documentation: https://docs.pimlico.io