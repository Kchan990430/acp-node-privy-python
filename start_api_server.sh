#!/bin/bash

# Start the ACP Python API Server
# This script sets up the environment and starts the FastAPI server

echo "🚀 Starting ACP Python API Server..."

# Set environment variables (update these with your actual values)
export PRIVY_APP_ID="cmebhuv1100ygld0c94coox0d"
export PRIVY_APP_SECRET="5jN66afnAJJfSGTd2Q7o6ABpHoTAucWdszF3TzSQ8JuFBgAY5uyVwuaGt2CsUzhsNs7vyXoShp5yKPTG4qLM9LYu"
export CHAIN_ENV="base-sepolia"  # or "base-mainnet"
export PORT="8000"
export HOST="0.0.0.0"

# Check if required environment variables are set
if [ "$PRIVY_APP_ID" = "your-privy-app-id" ] || [ -z "$PRIVY_APP_ID" ]; then
    echo "❌ Error: PRIVY_APP_ID is not set. Please update this script with your Privy app ID."
    exit 1
fi

if [ "$PRIVY_APP_SECRET" = "your-privy-app-secret" ] || [ -z "$PRIVY_APP_SECRET" ]; then
    echo "❌ Error: PRIVY_APP_SECRET is not set. Please update this script with your Privy app secret."
    exit 1
fi

echo "📋 Configuration:"
echo "   Chain: $CHAIN_ENV"
echo "   Port: $PORT"
echo "   Host: $HOST"
echo ""

# Check if poetry is installed
if ! command -v poetry &> /dev/null; then
    echo "⚠️  Poetry not found. Installing with pip..."
    # Install dependencies if needed
    if [ ! -d "venv" ]; then
        echo "📦 Creating virtual environment..."
        python3 -m venv venv
    fi
    
    # Activate virtual environment
    source venv/bin/activate
    
    # Install requirements
    echo "📦 Installing dependencies..."
    pip install -q --upgrade pip
    pip install -q fastapi uvicorn web3 pydantic requests python-socketio websocket-client jsonschema aiohttp eth-account eth-typing eth-utils pydantic-settings nest-asyncio cryptography
    
    # Install the virtuals_acp package
    pip install -q -e .
    
    # Run the API server
    echo "🔥 Starting server on http://$HOST:$PORT"
    echo "   API docs available at: http://localhost:$PORT/docs"
    echo ""
    echo "Press Ctrl+C to stop the server"
    echo ""
    python api_server.py
else
    echo "📦 Installing dependencies with Poetry..."
    poetry install
    
    # Start the server with poetry
    echo "🔥 Starting server on http://$HOST:$PORT"
    echo "   API docs available at: http://localhost:$PORT/docs"
    echo ""
    echo "Press Ctrl+C to stop the server"
    echo ""
    poetry run python api_server.py
fi