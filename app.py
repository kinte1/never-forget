from memory_store import save_memory, find_memory


while True:
    print()
    print("NEVER-FORGET")
    print("1. Save a memory")
    print("2. Find a memory")
    print("3. Exit")

    choice = input("Choose an option: ")

    if choice == "1":
        memory = input("What do you want me to remember? ")
        saved = save_memory(memory)

        if saved:
            print("Memory saved.")
        else:
            print("Memory already exists.")

    elif choice == "2":
        question = input("What do you want to find? ")
        result = find_memory(question, limit=3)

        if result:
            found_memory = False

            for score, memory in result:
                if score >= 0.5:
                    print("Memory found:", memory)
                    print("Match score:", round(score * 100, 1), "%")
                    found_memory = True

            if not found_memory:
                print("No Memory Found.")
        else:
            print("No Memory Found.")

    elif choice == "3":
        print("Goodbye!")
        break

