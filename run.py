import logging
from bot_service.bot import create_application
from logging_config import setup_logging

def main():
    # Configure logging
    setup_logging()
    
    logger = setup_logging(logstash_host='localhost', logstash_port=5000)
    logger.info("Starting bot...")

    # Create the bot application (handlers and rate limiter are registered there)
    application = create_application()

    # Start the Bot; run_polling initializes and shuts down the application itself
    application.run_polling()

if __name__ == '__main__':
    main()