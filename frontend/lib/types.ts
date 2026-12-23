/* ─────────────────────────────────────────────────────────────────
   Shared domain types — used across API routes, lib/api.ts, and
   page components. No mock data lives here.
───────────────────────────────────────────────────────────────── */

export interface TransportOption {
  id: string;
  /** Flight, train or bus name. Missing on itineraries saved before it was added. */
  name?: string;
  provider: string;
  type: string;
  departure: string;
  departureDate?: string;
  departureCity: string;
  arrival: string;
  arrivalDate?: string;
  arrivalCity: string;
  duration: string;
  stops: string;
  price: string;
  priceNum: number;
  currency: string;
  unitPrice: number;
  totalPrice: number;
  travellerCount: number;
  description: string;
  amenities: string[];
  cancellation: string;
  providerNote: string;
  /** Set when results come from the offer index. */
  priceCheckedAt?: string;
  priceConfirmed?: boolean;
  _beckn?: {
    fulfillment?: {
      start?: { time?: { timestamp?: string; range?: { start?: string } } };
      end?: { time?: { timestamp?: string; range?: { start?: string } } };
    };
  };
}

export interface StayOption {
  id: string;
  provider: string;
  name: string;
  location: string;
  rating: string;
  amenities: string[];
  pricePerNight: string;
  totalPrice: string;
  nights: number;
  image: string;
  images: string[];
  description: string;
  checkIn: string;
  checkOut: string;
  cancellation: string;
  providerNote: string;
  /** Set when results come from the offer index. */
  priceCheckedAt?: string;
  priceConfirmed?: boolean;
}

export interface ExperienceOption {
  id: string;
  provider: string;
  name: string;
  duration: string;
  price: string;
  priceNum: number;
  totalPrice: string;
  participants: number;
  availability: number;
  date: string;
  time: string;
  rating: string;
  category: string;
  image: string;
  images: string[];
  description: string;
  includes: string[];
  meetingPoint: string;
  cancellation: string;
  providerNote: string;
  /** Set when results come from the offer index. */
  priceCheckedAt?: string;
  priceConfirmed?: boolean;
}
