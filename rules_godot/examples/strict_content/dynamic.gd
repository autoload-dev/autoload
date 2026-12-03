extends Node


func find_resource(name: String) -> Resource:
    return load("res://" + name + ".tres")
