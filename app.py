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
        save_memory(memory)
        print("Memory saved.")

    elif choice == "2":
        question = input("What do you want to find? ")
        memory = find_memory(question)

        if memory:
            print("Memory found:", memory)
        else:
            print("No Memory Found.")

    elif choice == "3":
        print("Goodbye!")
        break
