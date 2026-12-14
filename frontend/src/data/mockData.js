import { CURRENCY, calculateOrderTotal } from "./catalog";

export const initialOrders = [
  {
    orderId: "ORD-1042",
    customerId: "CUST-101",
    customerName: "Rahul Sharma",
    items: [{ productId: "LAPTOP001", quantity: 1 }],
    totalAmount: calculateOrderTotal([{ productId: "LAPTOP001", quantity: 1 }]),
    currency: CURRENCY,
    status: "COMPLETED",
    date: "14 Dec 2026",
  },
  {
    orderId: "ORD-1041",
    customerId: "CUST-102",
    customerName: "Priya Verma",
    items: [{ productId: "MONITOR001", quantity: 1 }],
    totalAmount: calculateOrderTotal([{ productId: "MONITOR001", quantity: 1 }]),
    currency: CURRENCY,
    status: "PROCESSING",
    date: "14 Dec 2026",
  },
  {
    orderId: "ORD-1040",
    customerId: "CUST-103",
    customerName: "Amit Patel",
    items: [{ productId: "KEYBOARD001", quantity: 1 }],
    totalAmount: calculateOrderTotal([{ productId: "KEYBOARD001", quantity: 1 }]),
    currency: CURRENCY,
    status: "COMPLETED",
    date: "13 Dec 2026",
  },
  {
    orderId: "ORD-1039",
    customerId: "CUST-104",
    customerName: "Neha Singh",
    items: [{ productId: "HEADPHONE001", quantity: 1 }],
    totalAmount: calculateOrderTotal([{ productId: "HEADPHONE001", quantity: 1 }]),
    currency: CURRENCY,
    status: "FAILED",
    date: "13 Dec 2026",
  },
  {
    orderId: "ORD-1038",
    customerId: "CUST-105",
    customerName: "Karan Mehta",
    items: [{ productId: "MOUSE001", quantity: 1 }],
    totalAmount: calculateOrderTotal([{ productId: "MOUSE001", quantity: 1 }]),
    currency: CURRENCY,
    status: "COMPLETED",
    date: "12 Dec 2026",
  },
];

export const chartData = [
  { day: "Mon", orders: 24 },
  { day: "Tue", orders: 38 },
  { day: "Wed", orders: 31 },
  { day: "Thu", orders: 52 },
  { day: "Fri", orders: 43 },
  { day: "Sat", orders: 67 },
  { day: "Sun", orders: 58 },
];

export const workflowMonitorStages = [
  ["Order Validation", "Validate incoming customer details", "Active"],
  ["Inventory Check", "Verify product availability", "Ready"],
  ["Payment Processing", "Authorize the payment", "Ready"],
  ["Order Confirmation", "Complete and confirm the order", "Ready"],
];

export const workflowOverviewStages = [
  ["Validation", "Order data verification", "Active"],
  ["Inventory", "Stock availability", "Ready"],
  ["Payment", "Payment authorization", "Ready"],
  ["Confirmation", "Final order confirmation", "Ready"],
];
