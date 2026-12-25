// Ingredients and pairings, written by hand because the dataset has none.

// The usual main ingredients of each food. Allergens always come from the database.
export const INGREDIENTS = {
  "Aloo Paratha": ["wheat flour", "potato", "butter", "coriander", "spices"],
  "Bhel Puri": ["puffed rice", "onion", "tomato", "peanuts", "tamarind", "coriander"],
  "Butter Chicken": ["chicken", "tomato", "butter", "cream", "garlic", "spices"],
  "Chettinad Chicken": ["chicken", "pepper", "coconut", "curry leaves", "chilli", "spices"],
  "Chicken Kathi Roll": ["chicken", "flatbread", "egg", "onion", "spices"],
  "Chilli Paneer": ["paneer", "bell pepper", "onion", "soy sauce", "chilli"],
  "Chocolate Brownie": ["cocoa", "refined flour", "butter", "egg", "sugar"],
  "Chole Bhature": ["chickpeas", "refined flour", "onion", "tomato", "spices"],
  "Crab Masala": ["crab", "onion", "tomato", "coconut", "spices"],
  Dabeli: ["bread roll", "potato", "peanuts", "tamarind", "spices"],
  "Dal Makhani": ["black lentils", "kidney beans", "butter", "cream", "spices"],
  "Egg Biryani": ["rice", "egg", "onion", "mint", "spices"],
  "Egg Fried Rice": ["rice", "egg", "vegetables", "soy sauce", "garlic"],
  "Fish Fry": ["fish", "chilli", "turmeric", "lemon", "spices"],
  "Fruit Custard": ["milk", "custard", "fruit", "sugar"],
  "Grilled Chicken Bowl": ["chicken", "vegetables", "lemon", "pepper"],
  "Gulab Jamun": ["milk solids", "refined flour", "sugar syrup", "cardamom"],
  "Hyderabadi Chicken Biryani": ["rice", "chicken", "onion", "mint", "saffron", "spices"],
  "Idli Sambar": ["rice batter", "lentils", "vegetables", "tamarind", "curry leaves"],
  "Jeera Rice": ["rice", "cumin", "coriander"],
  "Kadai Paneer": ["paneer", "bell pepper", "onion", "tomato", "spices"],
  "Kung Pao Chicken": ["chicken", "peanuts", "bell pepper", "soy sauce", "chilli"],
  "Lemon Rice": ["rice", "lemon", "peanuts", "curry leaves", "mustard seeds", "turmeric"],
  "Masala Dosa": ["rice batter", "lentils", "potato", "onion", "mustard seeds"],
  "Medu Vada": ["lentils", "curry leaves", "pepper", "ginger"],
  "Millet Khichdi": ["millet", "lentils", "vegetables", "turmeric", "cumin"],
  "Mutton Biryani": ["rice", "mutton", "onion", "mint", "saffron", "spices"],
  "Mysore Masala Dosa": ["rice batter", "lentils", "potato", "chilli", "garlic"],
  "Paneer Biryani": ["rice", "paneer", "nuts", "onion", "mint", "spices"],
  "Paneer Butter Masala": ["paneer", "tomato", "butter", "cream", "spices"],
  "Paneer Tikka Salad": ["paneer", "cucumber", "tomato", "lemon", "spices"],
  "Pani Puri": ["crisp puris", "potato", "chickpeas", "mint", "tamarind"],
  "Pav Bhaji": ["bread roll", "vegetables", "potato", "butter", "spices"],
  "Peanut Chikki": ["peanuts", "jaggery"],
  "Prawn Curry": ["prawns", "coconut", "tomato", "curry leaves", "spices"],
  "Quinoa Salad": ["quinoa", "cucumber", "tomato", "nuts", "lemon"],
  Rasmalai: ["milk", "sugar", "saffron", "cardamom", "nuts"],
  "Rava Upma": ["semolina", "vegetables", "nuts", "curry leaves", "mustard seeds"],
  "Rogan Josh": ["mutton", "chilli", "ginger", "cardamom", "spices"],
  "Schezwan Fried Rice": ["rice", "vegetables", "schezwan sauce", "soy sauce", "garlic"],
  "Sprouts Chaat": ["sprouts", "onion", "tomato", "lemon", "coriander"],
  "Vada Pav": ["bread roll", "potato", "peanuts", "garlic", "chilli"],
  "Veg Dum Biryani": ["rice", "vegetables", "nuts", "mint", "saffron", "spices"],
  "Veg Hakka Noodles": ["noodles", "cabbage", "bell pepper", "soy sauce", "garlic"],
  "Veg Manchurian": ["cabbage", "refined flour", "soy sauce", "garlic", "ginger"],
  "Veg Thali": ["rice", "flatbread", "lentils", "vegetables", "milk", "spices"]
};

export const SWEETS = ["Gulab Jamun", "Rasmalai", "Fruit Custard", "Chocolate Brownie", "Peanut Chikki"];

// What goes well with each food
const PAIRS = {
  "Butter Chicken": ["Jeera Rice", "Aloo Paratha", "Gulab Jamun", "Rasmalai"],
  "Rogan Josh": ["Jeera Rice", "Aloo Paratha", "Gulab Jamun", "Rasmalai"],
  "Kadai Paneer": ["Jeera Rice", "Aloo Paratha", "Gulab Jamun", "Rasmalai"],
  "Paneer Butter Masala": ["Jeera Rice", "Aloo Paratha", "Gulab Jamun", "Rasmalai"],
  "Dal Makhani": ["Jeera Rice", "Aloo Paratha", "Gulab Jamun", "Rasmalai"],
  "Jeera Rice": ["Dal Makhani", "Butter Chicken", "Paneer Butter Masala", "Rogan Josh", "Gulab Jamun"],
  "Aloo Paratha": ["Dal Makhani", "Paneer Butter Masala", "Butter Chicken", "Gulab Jamun"],
  "Chole Bhature": ["Gulab Jamun", "Rasmalai"],
  "Veg Hakka Noodles": ["Chilli Paneer", "Veg Manchurian", "Kung Pao Chicken", "Chocolate Brownie"],
  "Schezwan Fried Rice": ["Chilli Paneer", "Veg Manchurian", "Kung Pao Chicken", "Chocolate Brownie"],
  "Egg Fried Rice": ["Chilli Paneer", "Veg Manchurian", "Kung Pao Chicken", "Chocolate Brownie"],
  "Chilli Paneer": ["Veg Hakka Noodles", "Schezwan Fried Rice", "Egg Fried Rice", "Chocolate Brownie"],
  "Veg Manchurian": ["Veg Hakka Noodles", "Schezwan Fried Rice", "Egg Fried Rice", "Chocolate Brownie"],
  "Kung Pao Chicken": ["Veg Hakka Noodles", "Schezwan Fried Rice", "Egg Fried Rice", "Chocolate Brownie"],
  "Egg Biryani": ["Gulab Jamun", "Rasmalai", "Fruit Custard"],
  "Hyderabadi Chicken Biryani": ["Gulab Jamun", "Rasmalai", "Fruit Custard"],
  "Mutton Biryani": ["Gulab Jamun", "Rasmalai", "Fruit Custard"],
  "Paneer Biryani": ["Gulab Jamun", "Rasmalai", "Fruit Custard"],
  "Veg Dum Biryani": ["Gulab Jamun", "Rasmalai", "Fruit Custard"],
  "Chettinad Chicken": ["Lemon Rice", "Masala Dosa", "Rasmalai"],
  "Lemon Rice": ["Chettinad Chicken", "Medu Vada", "Fruit Custard"],
  "Masala Dosa": ["Medu Vada", "Idli Sambar", "Masala Dosa", "Fruit Custard"],
  "Mysore Masala Dosa": ["Medu Vada", "Idli Sambar", "Masala Dosa", "Fruit Custard"],
  "Idli Sambar": ["Medu Vada", "Idli Sambar", "Masala Dosa", "Fruit Custard"],
  "Medu Vada": ["Medu Vada", "Idli Sambar", "Masala Dosa", "Fruit Custard"],
  "Rava Upma": ["Medu Vada", "Idli Sambar", "Masala Dosa", "Fruit Custard"],
  "Crab Masala": ["Jeera Rice", "Lemon Rice", "Fish Fry", "Fruit Custard"],
  "Prawn Curry": ["Jeera Rice", "Lemon Rice", "Fish Fry", "Fruit Custard"],
  "Fish Fry": ["Jeera Rice", "Lemon Rice", "Fish Fry", "Fruit Custard"],
  "Veg Thali": ["Gulab Jamun", "Rasmalai"]
};

const STREET = ["Pani Puri", "Bhel Puri", "Pav Bhaji", "Vada Pav", "Gulab Jamun", "Dabeli", "Chicken Kathi Roll"];
const WITH_STREET = ["Pani Puri", "Bhel Puri", "Pav Bhaji", "Vada Pav", "Gulab Jamun"];
const WITH_SWEETS = ["Pani Puri", "Masala Dosa", "Pav Bhaji", "Vada Pav"];
const WITH_OTHERS = ["Quinoa Salad", "Sprouts Chaat", "Grilled Chicken Bowl", "Fruit Custard"];

export function goesWith(food) {
  let list = PAIRS[food];
  if (!list) {
    if (SWEETS.includes(food)) list = WITH_SWEETS;
    else list = STREET.includes(food) ? WITH_STREET : WITH_OTHERS;
  }
  return list.filter((name) => name !== food);
}
