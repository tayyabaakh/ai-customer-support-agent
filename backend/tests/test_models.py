import unittest

from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Base,
    Conversation,
    Customer,
    Message,
    SenderType,
    Ticket,
    TicketPriority,
    TicketStatus,
    User,
    UserRole,
)


class ModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self) -> None:
        self.session.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_ticket_relationships_and_child_cascade(self) -> None:
        customer = Customer(full_name="Jordan Lee", email="jordan@example.com")
        agent = User(full_name="Support Agent", email="agent@example.com")
        ticket = Ticket(
            ticket_number="T-1001",
            subject="Cannot sign in",
            description="Login fails",
            customer=customer,
            assigned_user=agent,
        )
        conversation = Conversation(channel="website")
        conversation.messages.append(
            Message(sender_type=SenderType.CUSTOMER, content="Please help.")
        )
        ticket.conversations.append(conversation)

        self.session.add(ticket)
        self.session.commit()

        self.assertEqual(ticket.status, TicketStatus.OPEN)
        self.assertEqual(ticket.priority, TicketPriority.MEDIUM)
        self.assertEqual(ticket.customer.tickets, [ticket])
        self.assertEqual(ticket.assigned_user.assigned_tickets, [ticket])
        self.assertEqual(conversation.ticket, ticket)
        self.assertEqual(conversation.messages[0].conversation, conversation)
        self.assertIsNotNone(ticket.created_at)
        self.assertIsNotNone(conversation.messages[0].created_at)
        conversation_id = conversation.id
        message_id = conversation.messages[0].id

        self.session.delete(ticket)
        self.session.commit()
        self.assertIsNone(self.session.get(Conversation, conversation_id))
        self.assertIsNone(self.session.get(Message, message_id))

    def test_emails_and_ticket_numbers_must_be_unique(self) -> None:
        self.session.add(
            Customer(full_name="First Customer", email="same@example.com")
        )
        self.session.commit()
        self.session.add(
            Customer(full_name="Second Customer", email="same@example.com")
        )
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        self.session.add(User(full_name="First Agent", email="agent@example.com"))
        self.session.commit()
        self.session.add(User(full_name="Second Agent", email="agent@example.com"))
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        customer = self.session.scalar(
            select(Customer).where(Customer.email == "same@example.com")
        )
        self.session.add_all(
            [
                Ticket(
                    ticket_number="T-1002",
                    customer=customer,
                    subject="First",
                    description="First ticket",
                ),
                Ticket(
                    ticket_number="T-1002",
                    customer=customer,
                    subject="Duplicate",
                    description="Duplicate ticket",
                ),
            ]
        )
        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_invalid_enum_value_is_rejected(self) -> None:
        self.session.add(
            User(
                full_name="Invalid Role",
                email="invalid@example.com",
                role="owner",
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_datetime_columns_are_timezone_aware(self) -> None:
        self.assertTrue(Ticket.__table__.c.resolved_at.type.timezone)
        self.assertTrue(Message.__table__.c.created_at.type.timezone)


if __name__ == "__main__":
    unittest.main()
